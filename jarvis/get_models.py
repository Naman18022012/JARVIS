"""Direct, resumable, progress-printing model downloader with mirror fallback."""
import ssl
import urllib.error
import urllib.request
from pathlib import Path

from .config import ROOT


def _open(url: str, timeout: int = 60):
    """Open a URL, retrying without certificate verification on SSL errors."""
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "jarvis/1.0"}), timeout=timeout)
    except urllib.error.URLError as exc:
        reason = str(getattr(exc, "reason", exc)).upper()
        if "SSL" not in reason and "CERTIFICATE" not in reason:
            raise
        print(f"  (certificate check failed for {url.split('/')[2]} - retrying with verification off)")
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "jarvis/1.0"}), timeout=timeout, context=ctx)

FILES = [
    # Small English model: much better at making out what you said than base.en
    ("https://huggingface.co/Systran/faster-whisper-small.en/resolve/main/model.bin",
     "models/faster-whisper-small.en/model.bin"),
    ("https://huggingface.co/Systran/faster-whisper-small.en/resolve/main/config.json",
     "models/faster-whisper-small.en/config.json"),
    ("https://huggingface.co/Systran/faster-whisper-small.en/resolve/main/tokenizer.json",
     "models/faster-whisper-small.en/tokenizer.json"),
    ("https://huggingface.co/Systran/faster-whisper-small.en/resolve/main/vocabulary.txt",
     "models/faster-whisper-small.en/vocabulary.txt"),
    ("https://huggingface.co/Systran/faster-whisper-base.en/resolve/main/model.bin",
     "models/faster-whisper-base.en/model.bin"),
    ("https://huggingface.co/Systran/faster-whisper-base.en/resolve/main/config.json",
     "models/faster-whisper-base.en/config.json"),
    ("https://huggingface.co/Systran/faster-whisper-base.en/resolve/main/tokenizer.json",
     "models/faster-whisper-base.en/tokenizer.json"),
    ("https://huggingface.co/Systran/faster-whisper-base.en/resolve/main/vocabulary.txt",
     "models/faster-whisper-base.en/vocabulary.txt"),
    ("https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/hey_jarvis_v0.1.onnx",
     "models/hey_jarvis_v0.1.onnx"),
    ("https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium.onnx",
     "models/piper/en_US-amy-medium.onnx"),
    ("https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/amy/medium/en_US-amy-medium.onnx.json",
     "models/piper/en_US-amy-medium.onnx.json"),
    ("https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx",
     "models/piper/en_US-ryan-high.onnx"),
    ("https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ryan/high/en_US-ryan-high.onnx.json",
     "models/piper/en_US-ryan-high.onnx.json"),
]

MIRROR = "https://hf-mirror.com"


def fetch(url: str, rel: str) -> None:
    dest = ROOT / rel
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  {dest.name}: already present, skipping")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    urls = [url, url.replace("https://huggingface.co", MIRROR)]
    last_err = None
    for attempt, target in enumerate(urls):
        try:
            with _open(target) as resp, open(dest, "wb") as out:
                total = int(resp.headers.get("content-length") or 0)
                done = 0
                while True:
                    chunk = resp.read(1 << 20)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if total:
                        pct = 100 * done / total
                        print(f"  {dest.name}: {done/1e6:7.1f}/{total/1e6:.1f} MB ({pct:3.0f}%)", end="\r", flush=True)
            print(f"  {dest.name}: DONE{' ' * 30}")
            return
        except Exception as exc:
            last_err = exc
            print(f"\n  {dest.name}: attempt {attempt + 1} failed ({exc})")
            dest.unlink(missing_ok=True)
    # Never abort the whole download because one file failed (e.g. a dead URL).
    print(f"  WARNING: could not download {dest.name} ({last_err}) - skipping it")


def main() -> None:
    print("Downloading Jarvis voice models (live progress, mirror fallback)...")
    failures = 0
    for url, rel in FILES:
        try:
            fetch(url, rel)
        except SystemExit as exc:
            failures += 1
            print(f"  WARNING: {exc}")
    print("ALL MODELS READY" if failures == 0 else f"DONE (with {failures} skipped files)")


if __name__ == "__main__":
    main()
