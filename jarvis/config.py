import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def _load_env() -> None:
    env_path = ROOT / ".env"
    load_dotenv(env_path)
    if os.getenv("MISTRAL_API_KEY"):
        return
    if not env_path.exists():
        return
    raw = env_path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        text = raw.decode("utf-8-sig", errors="replace")
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def load_config() -> dict:
    _load_env()
    with open(ROOT / "config.yaml") as f:
        return yaml.safe_load(f)


def api_key() -> str:
    provider = os.getenv("JARVIS_LLM_PROVIDER", "groq")
    key = os.getenv(f"{provider.upper()}_API_KEY")
    if not key:
        raise SystemExit(
            f"{provider.upper()}_API_KEY missing. Copy .env.example to .env and set it."
        )
    return key
