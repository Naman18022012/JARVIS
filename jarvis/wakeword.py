import logging
from collections import deque

import numpy as np
import sounddevice as sd

from .config import ROOT

log = logging.getLogger("jarvis.wakeword")

SAMPLE_RATE = 16000
CHUNK_MS = 128


class WakeWordListener:
    """Streams mic audio through openWakeWord; yields utterances after activation.

    If the active mic delivers silence for 5s while waiting, automatically
    tries the other input devices until one hears something.
    """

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
        self.ring = deque(maxlen=SAMPLE_RATE * 2 // (SAMPLE_RATE * CHUNK_MS // 1000))
        self.listening = False

    def _device_order(self) -> list:
        all_inputs = [i for i in range(len(sd.query_devices())) if sd.query_devices(i)["max_input_channels"] > 0]
        if self.device is not None:
            return [self.device] + [i for i in all_inputs if i != self.device]
        try:
            default = sd.query_devices(kind="input")["index"]
        except Exception:
            default = None
        return ([None] if default is None else [None]) + [i for i in all_inputs if i != default]

    def _try_listen(self, device) -> np.ndarray | None:
        """One attempt on one device. Returns utterance audio, or None if mic was silent."""
        buffer: list[np.ndarray] = []
        silent = [0]
        dead = [False]
        quiet_chunks = [0]
        max_quiet = int(5000 / CHUNK_MS)
        self.ring.clear()
        self.model.reset()
        self._last_score = 0.0

        def callback(indata, frames, time_info, status):
            chunk = (indata[:, 0] * 32767).astype(np.int16)
            self.ring.append(chunk)
            scores = self.model.predict(chunk)
            score = max(scores.values())
            self._last_score = score
            if not self.listening:
                if float(np.abs(chunk).max()) < 50:
                    quiet_chunks[0] += 1
                else:
                    quiet_chunks[0] = 0
                if quiet_chunks[0] >= max_quiet:
                    dead[0] = True
                    return
                if score >= self.threshold:
                    self.listening = True
                    buffer.extend(self.ring)
                    self.ring.clear()
            elif self.listening:
                buffer.append(chunk)
                if score < self.threshold * 0.4:
                    silent[0] += 1
                else:
                    silent[0] = 0

        try:
            with sd.InputStream(device=device, samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=int(SAMPLE_RATE * CHUNK_MS / 1000), callback=callback):
                max_chunks = SAMPLE_RATE * 12 // (SAMPLE_RATE * CHUNK_MS // 1000)
                ticks = 0
                while not self.listening and not dead[0]:
                    sd.sleep(CHUNK_MS)
                    ticks += 1
                    if ticks % 10 == 0:
                        print(f"\r[wake word score: {self._last_score:.2f} / needs {self.threshold:.2f}]  ", end="", flush=True)
                if dead[0]:
                    return None
                print("\r" + " " * 60 + "\r", end="", flush=True)
                while silent[0] < self.silence_chunks and len(buffer) < max_chunks:
                    sd.sleep(CHUNK_MS)
        except Exception as exc:
            log.warning("mic %s failed: %s", device, exc)
            return None
        self.listening = False
        return np.concatenate(buffer).astype(np.float32) / 32767.0

    def listen(self) -> np.ndarray:
        """Blocking: returns full utterance audio, hopping mics if the current one is silent."""
        for device in self._device_order():
            audio = self._try_listen(device)
            if audio is not None:
                return audio
            name = "system default" if device is None else sd.query_devices(device)["name"]
            print(f"[mic '{name}' hears nothing, switching...]")
            self.listening = False
        print("[No mic on this laptop is picking up sound. Check the mute key or Settings > System > Sound > Input.]")
        sd.sleep(4000)
        return np.zeros(0, dtype=np.float32)
