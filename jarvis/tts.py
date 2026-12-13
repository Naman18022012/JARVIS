import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from .config import ROOT


class Speaker:
    """Local text-to-speech with Piper. Speaks text and, if possible, plays it."""

    def __init__(self, voice: str = "en_US-amy-medium"):
        self.voice = voice

    def _model_arg(self) -> str:
        local = ROOT / "models" / "piper" / f"{self.voice}.onnx"
        return str(local) if local.exists() else self.voice

    def say(self, text: str) -> None:
        if not text:
            return
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "reply.wav"
            proc = subprocess.run(
                [sys.executable, "-m", "piper", "--model", self._model_arg(), "--output_file", str(wav_path)],
                input=text.encode(),
                capture_output=True,
            )
            if proc.returncode != 0:
                print(f"[piper failed: {proc.stderr.decode()[:200]}] {text}")
                return
            self._play(wav_path)

    @staticmethod
    def _play(wav_path: Path) -> None:
        try:
            import sounddevice as sd
            import wave

            with wave.open(str(wav_path), "rb") as wav:
                frames = wav.readframes(wav.getnframes())
                audio = np.frombuffer(frames, dtype=np.int16)
                sd.play(audio, wav.getframerate())
                sd.wait()
        except Exception:
            subprocess.run(["aplay", str(wav_path)], check=False)
