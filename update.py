"""One-command updater: python update.py"""

import io
import shutil
import ssl
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ZIP_URL = "https://github.com/Naman18022012/JARVIS/archive/refs/heads/main.zip"
KEEP_NAMES = {".env", ".venv", "models", "jarvis.log", "memory.txt", "__pycache__"}


def _download(url: str) -> bytes:
    """Download with certificate verification, retrying without it if the
    certificate check fails (wrong PC clock, antivirus, or network proxy)."""
    try:
        return urllib.request.urlopen(url, timeout=60).read()
    except urllib.error.URLError as exc:
        reason = str(getattr(exc, "reason", exc)).upper()
        if "SSL" not in reason and "CERTIFICATE" not in reason:
            raise
        print("(certificate check failed - retrying with verification off)")
        print("  NOTE: if your PC clock or date is wrong, fix it in Windows Settings > Time & language")
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return urllib.request.urlopen(url, timeout=60, context=ctx).read()


def _is_kept(rel: str) -> bool:
    return any(part in KEEP_NAMES for part in Path(rel).parts)


def main() -> None:
    root = Path(__file__).resolve().parent
    # Snapshot the user's saved mic BEFORE overwriting config.yaml.
    saved_mic = _read_mic_section(root / "config.yaml")
    print("Downloading the latest JARVIS code from GitHub...")
    data = _download(ZIP_URL)
    z = zipfile.ZipFile(io.BytesIO(data))
    base = "JARVIS-main/"
    updated = 0
    for name in z.namelist():
        if not name.startswith(base) or name.endswith("/"):
            continue
        rel = name[len(base):]
        if not rel or _is_kept(rel):
            continue
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        with z.open(name) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst)
        updated += 1
    # config.yaml ships with defaults, but the user's saved mic must survive.
    _restore_mic_section(root / "config.yaml", saved_mic)
    print(f"Done. {updated} files updated.")


def _read_mic_section(config_path: Path):
    try:
        import yaml

        if config_path.exists():
            data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
            return data.get("mic")
    except Exception:
        pass
    return None


def _restore_mic_section(config_path: Path, saved_mic) -> None:
    """Re-add the user's saved mic: section after the config overlay."""
    try:
        import yaml

        if not saved_mic or not config_path.exists():
            return
        current = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        if not current.get("mic"):
            current["mic"] = saved_mic
            config_path.write_text(yaml.safe_dump(current, sort_keys=False), encoding="utf-8")
            print("Kept your saved mic settings.")
    except Exception as exc:
        print(f"(note: could not re-apply saved mic settings: {exc})")
    print("Untouched, as always: .env, .venv, models/, memory.txt, jarvis.log")
    print("Now restart Jarvis:  python -m jarvis.voice_main")


if __name__ == "__main__":
    main()
