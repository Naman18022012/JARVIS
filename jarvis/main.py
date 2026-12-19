import logging
import os

from .config import ROOT, load_config
from .llm import LLMClient
from .persona import build_system_prompt
from .tools import available_spec, registry, make_registry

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


def build_client(cfg: dict, speaker=None, transcriber=None) -> LLMClient:
    global registry
    registry.clear()
    llm_cfg = cfg["llm"]
    os.environ.setdefault("JARVIS_LLM_PROVIDER", llm_cfg["provider"])
    from .config import api_key

    key = api_key()
    registry.update(
        make_registry(
            cfg["tools"]["allowed_root"],
            cfg["tools"].get("blocked_commands", []),
            memory_path=ROOT / "memory.txt",
            api_key=key,
            base_url=llm_cfg["base_url"],
            model=llm_cfg["model"],
            speaker=speaker,
            vision_enabled=cfg["tools"].get("vision", False),
            browser=cfg["tools"].get("browser", "default"),
            home_city=cfg["tools"].get("home_city", "Delhi"),
            transcriber=transcriber,
        )
    )

    return LLMClient(
        key,
        llm_cfg["model"],
        base_url=llm_cfg["base_url"],
        system_prompt_fn=build_system_prompt,
        reasoning_effort=llm_cfg.get("reasoning_effort"),
    )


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
            reply = client.chat(user_text, available_spec())
        except Exception as exc:
            print(f"jarvis > [problem] {exc}\n")
            continue
        print(f"jarvis > {reply}\n")


if __name__ == "__main__":
    main()
