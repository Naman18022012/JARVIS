from pathlib import Path

from .config import ROOT

BASE_PROMPT = (
    "You are Jarvis, a personal AI assistant inspired by Tony Stark's J.A.R.V.I.S. "
    "You are concise, a little witty, and get straight to the point. "
    "Use the available tools whenever they help; narrate briefly what you did. "
    "If the user asks you to remember something long-term, call the remember tool."
)


def build_system_prompt() -> str:
    parts = [BASE_PROMPT]
    persona_file = ROOT / "persona.md"
    if persona_file.exists():
        parts.append(persona_file.read_text(encoding="utf-8").strip())
    memory_file = ROOT / "memory.txt"
    if memory_file.exists():
        facts = memory_file.read_text(encoding="utf-8").strip()
        if facts:
            parts.append("Facts you have permanently remembered about the user:\n" + facts)
    return "\n\n".join(parts)
