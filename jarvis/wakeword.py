import difflib
import logging
import re
from collections import deque

import numpy as np
import sounddevice as sd

log = logging.getLogger("jarvis.wakeword")

SAMPLE_RATE = 16000
CHUNK_MS = 128


def input_devices() -> list[tuple[int, str]]:
    return [
        (i, sd.query_devices(i)["name"])
        for i in range(len(sd.query_devices()))
        if sd.query_devices(i)["max_input_channels"] > 0
    ]


def find_device_by_name(name: str) -> int | None:
    """Find an input device by (fuzzy) name, since Windows renumbers devices on replug."""
    want = name.lower().strip()
    exact = [i for i, n in input_devices() if n.lower() == want]
    if exact:
        return exact[0]
    partial = [i for i, n in input_devices() if want in n.lower() or n.lower() in want]
    if partial:
        return partial[0]
    best, best_ratio = None, 0.0
    for i, n in input_devices():
        ratio = difflib.SequenceMatcher(None, n.lower(), want).ratio()
        if ratio > best_ratio:
            best, best_ratio = i, ratio
    return best if best_ratio >= 0.6 else None


# Whisper mangles very short wake words ("hey" -> "a", "eh", "hay"); accept common
# transcriptions of single-word wake phrases.
SHORT_WORD_VARIANTS = {
    "hey": {"a", "eh", "ay", "hay", "he", "ey", "haye", "fay", "kay"},
    "hi": {"i", "a", "eh", "hey"},
    "yo": {"you", "ya"},
    "jarvis": {"jervis", "jarvic", "servis"},
}


def wake_hit(text: str, phrase: str) -> str | None:
    """Fuzzy-match the wake phrase in transcribed text.

    Returns the text AFTER the phrase ("" = wake word only, None = no match).
    Tolerates transcription variants like 'wake up dumb' for 'wake up dume'.
    """
    tokens = re.findall(r"[a-z0-9']+", text.lower())
    ptokens = re.findall(r"[a-z0-9']+", phrase.lower())
    target = "".join(ptokens)
    if not tokens or not target:
        return None
    targets = [target]
    if len(ptokens) == 1 and len(tokens) == 1:
        # A bare one-word utterance that whisper mangled ("hey" -> "a", "eh", "hay").
        if tokens[0] in SHORT_WORD_VARIANTS.get(target, ()):
            return ""
    sizes = sorted({s for s in (len(ptokens) - 1, len(ptokens), len(ptokens) + 1) if s >= 1}, reverse=True)
    for size in sizes:
        if size == len(ptokens):
            min_ratio = 0.72
        elif size > len(ptokens):
            min_ratio = 0.9
        else:
            min_ratio = 0.8
        for i in range(max(0, len(tokens) - size + 1)):
            window = "".join(tokens[i : i + size])
            if not window:
                continue
            if any(difflib.SequenceMatcher(None, window, t).ratio() >= min_ratio for t in targets):
                return " ".join(tokens[i + size :])
    return None


class WakeWordListener:
    """Voice-activity listener: returns utterance audio whenever speech happens.

    Mic auto-hops if the current device delivers pure silence for 5 seconds.
    """

    def __init__(self, silence_ms: int = 700, device=None):
        self.silence_chunks = silence_ms // CHUNK_MS
        self.device = device
        self.ring = deque(maxlen=int(SAMPLE_RATE * 1.5) // (SAMPLE_RATE * CHUNK_MS // 1000))

    def _device_order(self) -> list:
        all_inputs = [i for i in range(len(sd.query_devices())) if sd.query_devices(i)["max_input_channels"] > 0]
        if self.device is not None:
            return [self.device] + [i for i in all_inputs if i != self.device]
        try:
            default = sd.query_devices(kind="input")["index"]
        except Exception:
            default = None
        return [None] + [i for i in all_inputs if i != default]

    def _try_listen(self, device) -> np.ndarray | None:
        buffer: list[np.ndarray] = []
        state = ["idle"]
        silent = [0]
        dead = [False]
        quiet = [0]
        floor = [0.005]
        self._level = 0.0
        self._threshold = 0.012
        max_quiet = int(5000 / CHUNK_MS)
        self.ring.clear()

        def callback(indata, frames, time_info, status):
            chunk = indata[:, 0]
            peak = float(np.abs(chunk).max())
            if state[0] == "idle":
                self._level = peak
                if peak < floor[0] * 2:
                    floor[0] = 0.8 * floor[0] + 0.2 * peak + 1e-4
                self._threshold = min(0.15, max(0.012, floor[0] * 4))
                self.ring.append(chunk)
                if peak < 0.001:
                    quiet[0] += 1
                else:
                    quiet[0] = 0
                if quiet[0] >= max_quiet:
                    dead[0] = True
                    return
                if peak >= self._threshold:
                    state[0] = "speaking"
                    buffer.extend(self.ring)
                    self.ring.clear()
                    buffer.append(chunk)
            elif state[0] == "speaking":
                buffer.append(chunk)
                if peak < max(0.004, floor[0] * 2):
                    silent[0] += 1
                else:
                    silent[0] = 0

        try:
            with sd.InputStream(device=device, samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=int(SAMPLE_RATE * CHUNK_MS / 1000), callback=callback):
                max_chunks = SAMPLE_RATE * 10 // (SAMPLE_RATE * CHUNK_MS // 1000)
                ticks = 0
                while state[0] == "idle" and not dead[0]:
                    sd.sleep(CHUNK_MS)
                    ticks += 1
                    if ticks % 10 == 0:
                        print(
                            f"\r[listening... level {self._level:.3f} / speech at {self._threshold:.3f}]  ",
                            end="",
                            flush=True,
                        )
                if dead[0]:
                    return None
                print(f"\r[speech detected, level {self._level:.3f}]" + " " * 20)
                while silent[0] < self.silence_chunks and len(buffer) < max_chunks:
                    sd.sleep(CHUNK_MS)
        except Exception as exc:
            log.warning("mic %s failed: %s", device, exc)
            return None
        if len(buffer) < 3:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(buffer).astype(np.float32)

    def listen(self) -> np.ndarray:
        """Blocking: returns utterance audio, hopping mics if the current one is silent."""
        for device in self._device_order():
            audio = self._try_listen(device)
            if audio is not None:
                return audio
            name = "system default" if device is None else sd.query_devices(device)["name"]
            print(f"[mic '{name}' hears nothing, switching...]")
        print("[No mic on this laptop is picking up sound. Check the mute key or Settings > System > Sound > Input.]")
        sd.sleep(4000)
        return np.zeros(0, dtype=np.float32)
