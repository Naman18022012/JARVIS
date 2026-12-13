import logging

from .config import ROOT, api_key, load_config
from .llm import LLMClient
from .persona import build_system_prompt
from .tools import TOOLS_SPEC, registry, make_registry

logging.basicConfig(
    filename="jarvis.log",
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)

BANNER = """
   __   _  _______  ______  _______
  |  | | ||   _   ||      ||   |   |
  |  |_| ||   ___||  ---  |   |   |
  |   _  ||   |___|   ---  |   |   |
  |__| |__||______|______|__|___|__|

  Text mode. Type 'exit' to quit, 'reset' to clear memory.
"""


def build_client(cfg: dict) -> LLMClient:
    global registry
    registry.clear()
    registry.update(
        make_registry(
            cfg["tools"]["allowed_root"],
            cfg["tools"].get("blocked_commands", []),
            memory_path=ROOT / "memory.txt",
        )
    )
    return LLMClient(api_key(), cfg["llm"]["model"], system_prompt_fn=build_system_prompt)


def main() -> None:
    cfg = load_config()
    client = build_client(cfg)
    print(BANNER)
    while True:
        try:
            user_text = input("you > ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break
        if not user_text:
            continue
        if user_text.lower() in {"exit", "quit"}:
            print("Goodbye.")
            break
        if user_text.lower() == "reset":
            client.reset()
            print("Memory cleared.")
            continue
        try:
            reply = client.chat(user_text, TOOLS_SPEC)
        except RuntimeError as exc:
            print(f"jarvis > [problem] {exc}\n")
            continue
        print(f"jarvis > {reply}\n")


if __name__ == "__main__":
    main()
