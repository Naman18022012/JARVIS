import numpy as np

from .config import ROOT

SAMPLE_RATE = 16000


class Transcriber:
    """Local speech-to-text with faster-whisper."""

    def __init__(self, model_size: str = "base.en"):
        from faster_whisper import WhisperModel

        # Prefer bigger local models for accuracy: small.en hears words much
        # better than base.en. Falls back automatically if a model is missing.
        candidates = [model_size, "models/faster-whisper-small.en", "models/faster-whisper-base.en"]
        chosen = None
        for cand in candidates:
            local = ROOT / cand
            if (local / "model.bin").exists():
                chosen = str(local)
                break
        if chosen is None:
            chosen = model_size  # let faster-whisper resolve/download it
        if chosen != str(model_size):
            print(f"[ears] using speech model: {chosen}")
        self.model = WhisperModel(chosen, device="cpu", compute_type="int8")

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
            beam_size=5,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
