import json
import logging

import httpx

log = logging.getLogger("jarvis.llm")

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"


class LLMClient:
    """Chat client for Mistral API. Ollama support slots in here later:
    same tool-calling contract, different base_url."""

    def __init__(self, api_key: str, model: str, system_prompt_fn=None):
        self.api_key = api_key
        self.model = model
        self.system_prompt_fn = system_prompt_fn
        self.messages: list[dict] = []

    def reset(self) -> None:
        self.messages = []

    def chat(self, user_text: str, tools: list[dict], max_turns: int = 6) -> str:
        self.messages.append({"role": "user", "content": user_text})
        for _ in range(max_turns):
            reply = self._call(tools)
            choice = reply["choices"][0]
            message = choice["message"]
            self.messages.append(message)
            if not message.get("tool_calls"):
                return message["content"] or ""
            for call in message["tool_calls"]:
                yield_message = self._dispatch_tool(call)
                if yield_message:
                    self.messages.append(
                        {"role": "tool", "name": call["function"]["name"], "content": yield_message}
                    )
        return "I hit my tool-use limit for that request. Try rephrasing?"

    def _call(self, tools: list[dict]) -> dict:
        messages = list(self.messages)
        if self.system_prompt_fn:
            messages.insert(0, {"role": "system", "content": self.system_prompt_fn()})
        body = {"model": self.model, "messages": messages, "tools": tools}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        with httpx.Client(timeout=60) as client:
            response = client.post(MISTRAL_URL, json=body, headers=headers)
            response.raise_for_status()
            return response.json()

    def _dispatch_tool(self, call: dict) -> str:
        from .tools import registry

        name = call["function"]["name"]
        try:
            args = json.loads(call["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            return f"Error: invalid JSON arguments for {name}"
        handler = registry.get(name)
        if handler is None:
            return f"Error: unknown tool {name}"
        log.info("tool call: %s(%s)", name, args)
        try:
            return handler(**args)
        except Exception as exc:
            log.exception("tool %s failed", name)
            return f"Error: {exc}"
