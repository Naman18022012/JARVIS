import inspect
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

from .config import ROOT


class Speaker:
    """Local text-to-speech with Piper. Loads the voice once, then speaks fast."""

    def __init__(self, voice: str = "en_US-amy-medium"):
        self.voice = voice
        self._voice = None

    def _model_path(self) -> str:
        local = ROOT / "models" / "piper" / f"{self.voice}.onnx"
        return str(local) if local.exists() else self.voice

    def _load_voice(self):
        if self._voice is None:
            from piper import PiperVoice

            self._voice = PiperVoice.load(self._model_path())
        return self._voice

    def _synthesize(self, voice, text: str, wav_file: wave.Wave_write) -> None:
        if hasattr(voice, "synthesize_wav"):
            voice.synthesize_wav(text, wav_file)
            return
        params = inspect.signature(voice.synthesize).parameters
        if len(params) >= 3 and "syn_config" in list(params)[1:3]:
            from piper import SynthesisConfig

            voice.synthesize(text, SynthesisConfig(), wav_file)
        else:
            voice.synthesize(text, wav_file)

    def say(self, text: str) -> None:
        if not text:
            return
        try:
            voice = self._load_voice()
        except Exception as exc:
            print(f"[piper load failed: {exc}]")
            self._say_subprocess(text)
            return
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "reply.wav"
            try:
                with wave.open(str(wav_path), "wb") as wav_file:
                    self._synthesize(voice, text, wav_file)
                self._play(wav_path)
            except Exception as exc:
                print(f"[piper in-process failed: {exc}; falling back]")
                self._say_subprocess(text)

    def _say_subprocess(self, text: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "reply.wav"
            proc = subprocess.run(
                [sys.executable, "-m", "piper", "--model", self._model_path(), "--output_file", str(wav_path)],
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

            with wave.open(str(wav_path), "rb") as wav:
                frames = wav.readframes(wav.getnframes())
                audio = np.frombuffer(frames, dtype=np.int16)
                sd.play(audio, wav.getframerate())
                sd.wait()
        except Exception:
            subprocess.run(["aplay", str(wav_path)], check=False)
