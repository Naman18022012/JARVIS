import logging
from collections import deque

import numpy as np
import sounddevice as sd

from .config import ROOT

log = logging.getLogger("jarvis.wakeword")

SAMPLE_RATE = 16000
CHUNK_MS = 128
CHUNK_SAMPLES = SAMPLE_RATE * CHUNK_MS // 1000


def find_device_by_name(name: str) -> int | None:
    """Find an input device by (fuzzy) name, since Windows renumbers devices on replug."""
    import difflib

    want = name.lower().strip()
    devs = [
        (i, sd.query_devices(i)["name"])
        for i in range(len(sd.query_devices()))
        if sd.query_devices(i)["max_input_channels"] > 0
    ]
    exact = [i for i, n in devs if n.lower() == want]
    if exact:
        return exact[0]
    partial = [i for i, n in devs if want in n.lower() or n.lower() in want]
    if partial:
        return partial[0]
    best, best_ratio = None, 0.0
    for i, n in devs:
        ratio = difflib.SequenceMatcher(None, n.lower(), want).ratio()
        if ratio > best_ratio:
            best, best_ratio = i, ratio
    return best if best_ratio >= 0.6 else None


class WakeWordListener:
    """Streams mic audio through openWakeWord; yields utterances after activation."""

    def __init__(self, threshold: float = 0.5, silence_ms: int = 700, device=None):
        from openwakeword.model import Model

        local = ROOT / "models" / "hey_jarvis_v0.1.onnx"
        if local.exists():
            self.model = Model(wakeword_models=[str(local)], inference_framework="onnx")
        else:
            from openwakeword.utils import download_models

            download_models()
            self.model = Model(wakeword_models=["hey_jarvis_v0.1"], inference_framework="onnx")
        self.threshold = threshold
        self.device = device
        self.silence_chunks = silence_ms // CHUNK_MS
        self.ring = deque(maxlen=SAMPLE_RATE * 2 // (SAMPLE_RATE * CHUNK_MS // 1000))
        self.listening = False

    def listen(self) -> np.ndarray:
        """Blocking generator loop: returns full utterance audio once detected."""
        buffer: list[np.ndarray] = []
        silent = [0]
        listened = [0]
        self.ring.clear()
        self.model.reset()
        self._recent = deque(maxlen=max(1, 2000 // CHUNK_MS))  # peaks of last ~2s
        self._utt_peak = 0.0

        def callback(indata, frames, time_info, status):
            chunk = (indata[:, 0] * 32767).astype(np.int16)
            self.ring.append(chunk)
            scores = self.model.predict(chunk)
            score = max(scores.values())
            self._last_score = score
            peak = float(np.abs(chunk).max()) / 32767.0 if chunk.size else 0.0
            self._last_peak = peak
            if not self.listening and score >= self.threshold:
                self.listening = True
                buffer.extend(self.ring)
                self.ring.clear()
            elif self.listening:
                buffer.append(chunk)
                listened[0] += 1
                if peak > self._utt_peak:
                    self._utt_peak = peak
                self._recent.append(peak)
                # End of speech = wake score drops AND the mic is actually quiet.
                # Score alone dips during normal speech and cut people off mid-sentence.
                # The quiet level is RELATIVE to the last ~2 seconds of speech (a
                # rolling window, so a loud "hey jarvis" followed by a quieter
                # question doesn't get the question treated as silence), and the
                # first ~1.5s can never end the utterance - that is when the wake
                # word is still ringing and a breath would cut you off.
                quiet = max(0.006, max(self._recent) * 0.3)
                if (
                    score < self.threshold * 0.4
                    and peak < quiet
                    and listened[0] >= 1500 // CHUNK_MS
                ):
                    silent[0] += 1
                else:
                    silent[0] = 0

        self._last_score = 0.0
        self._last_peak = 0.0
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=CHUNK_SAMPLES, callback=callback, device=self.device):
            max_chunks = SAMPLE_RATE * 20 // CHUNK_SAMPLES  # cap utterance at 20s
            ticks = 0
            while not self.listening:
                sd.sleep(CHUNK_MS)
                ticks += 1
                if ticks % 10 == 0:
                    print(
                        f"\r[wake word score: {self._last_score:.2f} / needs {self.threshold:.2f}   mic level: {self._last_peak:.3f}]  ",
                        end="",
                        flush=True,
                    )
            print("\r" + " " * 50 + "\r", end="", flush=True)
            while silent[0] < self.silence_chunks and len(buffer) < max_chunks:
                sd.sleep(CHUNK_MS)
        self.listening = False
        audio = np.concatenate(buffer).astype(np.float32) / 32767.0
        print(f"[heard {len(audio) / SAMPLE_RATE:.1f}s of speech, mic peak {self._utt_peak:.3f}]")
        return audio
