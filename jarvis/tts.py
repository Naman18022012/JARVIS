import asyncio
import inspect
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

from .config import ROOT


class Speaker:
    """Text-to-speech: Edge neural voice first (natural), Piper as offline fallback."""

    def __init__(self, voice: str = "en-GB-RyanNeural", piper_voice: str = "en_US-amy-medium"):
        self.voice = voice
        self.piper_voice = piper_voice
        self._piper = None
        self._edge_ok = None

    def say(self, text: str) -> None:
        if not text:
            return
        if self._say_edge(text):
            return
        self._say_piper(text)

    def _say_edge(self, text: str) -> bool:
        if self._edge_ok is False:
            return False
        try:
            import edge_tts

            async def generate(out: Path) -> None:
                await edge_tts.Communicate(text, self.voice).save(str(out))

            with tempfile.TemporaryDirectory() as tmp:
                mp3_path = Path(tmp) / "reply.mp3"
                asyncio.run(generate(mp3_path))
                self._play_mp3(mp3_path)
            self._edge_ok = True
            return True
        except Exception as exc:
            if self._edge_ok is None:
                print(f"[edge-tts unavailable ({exc}); using piper voice instead]")
            self._edge_ok = False
            return False

    def _play_mp3(self, mp3_path: Path) -> None:
        import miniaudio
        import sounddevice as sd

        decoded = miniaudio.mp3_read_file_s16(str(mp3_path))
        audio = np.array(decoded.samples, dtype=np.int16)
        sd.play(audio, decoded.sample_rate)
        sd.wait()

    def _piper_model_path(self) -> str:
        local = ROOT / "models" / "piper" / f"{self.piper_voice}.onnx"
        return str(local) if local.exists() else self.piper_voice

    def _load_piper(self):
        if self._piper is None:
            from piper import PiperVoice

            self._piper = PiperVoice.load(self._piper_model_path())
        return self._piper

    def _piper_synthesize(self, voice, text: str, wav_file: wave.Wave_write) -> None:
        if hasattr(voice, "synthesize_wav"):
            voice.synthesize_wav(text, wav_file)
            return
        params = inspect.signature(voice.synthesize).parameters
        if len(params) >= 3 and "syn_config" in list(params)[1:3]:
            from piper import SynthesisConfig

            voice.synthesize(text, SynthesisConfig(), wav_file)
        else:
            voice.synthesize(text, wav_file)

    def _say_piper(self, text: str) -> None:
        try:
            voice = self._load_piper()
        except Exception as exc:
            print(f"[piper load failed: {exc}]")
            self._say_piper_subprocess(text)
            return
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "reply.wav"
            try:
                with wave.open(str(wav_path), "wb") as wav_file:
                    self._piper_synthesize(voice, text, wav_file)
                self._play_wav(wav_path)
            except Exception as exc:
                print(f"[piper in-process failed: {exc}; falling back]")
                self._say_piper_subprocess(text)

    def _say_piper_subprocess(self, text: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "reply.wav"
            proc = subprocess.run(
                [sys.executable, "-m", "piper", "--model", self._piper_model_path(), "--output_file", str(wav_path)],
                input=text.encode(),
                capture_output=True,
            )
            if proc.returncode != 0:
                print(f"[piper failed: {proc.stderr.decode()[:200]}] {text}")
                return
            self._play_wav(wav_path)

    @staticmethod
    def _play_wav(wav_path: Path) -> None:
        try:
            import sounddevice as sd

            with wave.open(str(wav_path), "rb") as wav:
                frames = wav.readframes(wav.getnframes())
                audio = np.frombuffer(frames, dtype=np.int16)
                sd.play(audio, wav.getframerate())
                sd.wait()
        except Exception:
            subprocess.run(["aplay", str(wav_path)], check=False)
