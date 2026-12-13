"""One-command updater: python update.py"""

import io
import shutil
import urllib.request
import zipfile
from pathlib import Path

ZIP_URL = "https://github.com/Naman18022012/JARVIS/archive/refs/heads/main.zip"
KEEP_NAMES = {".env", ".venv", "models", "jarvis.log", "memory.txt", "__pycache__"}


def _is_kept(rel: str) -> bool:
    return any(part in KEEP_NAMES for part in Path(rel).parts)


def main() -> None:
    root = Path(__file__).resolve().parent
    print("Downloading the latest JARVIS code from GitHub...")
    data = urllib.request.urlopen(ZIP_URL).read()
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
    print(f"Done. {updated} files updated.")
    print("Untouched, as always: .env, .venv, models/, memory.txt, jarvis.log")
    print("Now restart Jarvis:  python -m jarvis.voice_main")


if __name__ == "__main__":
    main()
