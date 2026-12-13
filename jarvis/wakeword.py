import logging
from collections import deque

import numpy as np
import sounddevice as sd

from .config import ROOT

log = logging.getLogger("jarvis.wakeword")

SAMPLE_RATE = 16000
CHUNK_MS = 128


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
        self.silence_chunks = silence_ms // CHUNK_MS
        self.device = device
        if device is not None:
            print(f"Using mic [{device}]: {sd.query_devices(device)['name']}")
        self.ring = deque(maxlen=SAMPLE_RATE * 2 // (SAMPLE_RATE * CHUNK_MS // 1000))
        self.listening = False

    def listen(self) -> np.ndarray:
        """Blocking generator loop: returns full utterance audio once detected."""
        buffer: list[np.ndarray] = []
        silent = [0]
        self.ring.clear()
        self.model.reset()

        def callback(indata, frames, time_info, status):
            chunk = (indata[:, 0] * 32767).astype(np.int16)
            self.ring.append(chunk)
            scores = self.model.predict(chunk)
            score = max(scores.values())
            self._last_score = score
            if not self.listening and score >= self.threshold:
                self.listening = True
                buffer.extend(self.ring)
                self.ring.clear()
            elif self.listening:
                buffer.append(chunk)
                if score < self.threshold * 0.4:
                    silent[0] += 1
                else:
                    silent[0] = 0

        self._last_score = 0.0
        with sd.InputStream(device=self.device, samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=int(SAMPLE_RATE * CHUNK_MS / 1000), callback=callback):
            max_chunks = SAMPLE_RATE * 12 // (SAMPLE_RATE * CHUNK_MS // 1000)
            ticks = 0
            while not self.listening:
                sd.sleep(CHUNK_MS)
                ticks += 1
                if ticks % 10 == 0:
                    print(f"\r[wake word score: {self._last_score:.2f} / needs {self.threshold:.2f}]  ", end="", flush=True)
            print("\r" + " " * 50 + "\r", end="", flush=True)
            while silent[0] < self.silence_chunks and len(buffer) < max_chunks:
                sd.sleep(CHUNK_MS)
        self.listening = False
        return np.concatenate(buffer).astype(np.float32) / 32767.0
