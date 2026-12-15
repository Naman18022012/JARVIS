import numpy as np

from .config import ROOT

SAMPLE_RATE = 16000


class Transcriber:
    """Local speech-to-text with faster-whisper."""

    def __init__(self, model_size: str = "base.en"):
        from faster_whisper import WhisperModel

        local = ROOT / model_size
        if (local / "model.bin").exists():
            model_size = str(local)
        else:
            base = ROOT / "models" / "faster-whisper-base.en"
            if (base / "model.bin").exists():
                print(f"[{model_size} not downloaded yet - using base.en. Run: python -m jarvis.get_models]")
                model_size = str(base)
        self.model = WhisperModel(model_size, device="cpu", compute_type="int8")

    def transcribe(self, audio: np.ndarray, sample_rate: int = SAMPLE_RATE) -> str:
        if sample_rate != SAMPLE_RATE:
            audio = np.interp(
                np.linspace(0, len(audio) / sample_rate, int(len(audio) / sample_rate * SAMPLE_RATE)),
                np.arange(len(audio)) / sample_rate,
                audio,
            )
        peak = float(np.abs(audio).max()) if len(audio) else 0.0
        if 0.0005 < peak < 0.25:
            audio = audio * (0.7 / peak)
        segments, _ = self.model.transcribe(
            audio,
            language="en",
            beam_size=1,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
