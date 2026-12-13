import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


def load_config() -> dict:
    load_dotenv(ROOT / ".env")
    with open(ROOT / "config.yaml") as f:
        return yaml.safe_load(f)


def api_key() -> str:
    key = os.getenv("MISTRAL_API_KEY")
    if not key:
        raise SystemExit("MISTRAL_API_KEY missing. Copy .env.example to .env and set it.")
    return key
