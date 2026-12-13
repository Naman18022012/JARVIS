import json
import logging
import time

import httpx

log = logging.getLogger("jarvis.llm")

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"


class LLMClient:
    """Chat client for OpenAI-compatible APIs (Mistral, Groq, Ollama, ...).
    Tool calling uses the same schema across providers."""

    def __init__(self, api_key: str, model: str, base_url: str = MISTRAL_URL, system_prompt_fn=None, reasoning_effort: str | None = None):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.system_prompt_fn = system_prompt_fn
        self.reasoning_effort = reasoning_effort
        self.messages: list[dict] = []

    def reset(self) -> None:
        self.messages = []

    def _trim_history(self, limit: int = 20) -> None:
        if len(self.messages) <= limit:
            return
        trimmed = self.messages[-limit:]
        while trimmed and trimmed[0].get("role") != "user":
            trimmed.pop(0)
        self.messages = trimmed
        log.info("history trimmed to %d messages", len(self.messages))

    def chat(self, user_text: str, tools: list[dict], max_turns: int = 6) -> str:
        self._trim_history()
        self.messages.append({"role": "user", "content": user_text})
        for _ in range(max_turns):
            reply = self._call(tools)
            choice = reply["choices"][0]
            message = choice["message"]
            self.messages.append(self._sanitize_message(message))
            if not message.get("tool_calls"):
                return message["content"] or ""
            for call in message["tool_calls"]:
                yield_message = self._dispatch_tool(call)
                if yield_message:
                    self.messages.append(
                        {"role": "tool", "tool_call_id": call.get("id") or "call_0", "content": yield_message}
                    )
        return "I hit my tool-use limit for that request. Try rephrasing?"

    @staticmethod
    def _sanitize_message(message: dict) -> dict:
        clean = {"role": message.get("role", "assistant")}
        content = message.get("content")
        if content is not None:
            clean["content"] = content
        tool_calls = message.get("tool_calls")
        if tool_calls:
            calls = []
            for i, call in enumerate(tool_calls):
                fn = call.get("function", {})
                args = fn.get("arguments")
                if not isinstance(args, str):
                    args = json.dumps(args or {})
                entry = {"id": call.get("id") or f"call_{i}", "type": "function",
                         "function": {"name": fn.get("name"), "arguments": args}}
                if call.get("extra_content") is not None:
                    entry["extra_content"] = call["extra_content"]
                calls.append(entry)
            clean["tool_calls"] = calls
        return clean

    def _call(self, tools: list[dict]) -> dict:
        messages = list(self.messages)
        if self.system_prompt_fn:
            messages.insert(0, {"role": "system", "content": self.system_prompt_fn()})
        body = {"model": self.model, "messages": messages, "tools": tools}
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        headers = {"Authorization": f"Bearer {self.api_key}"}
        last_error = None
        for attempt in range(3):
            try:
                with httpx.Client(timeout=60) as client:
                    response = client.post(self.base_url, json=body, headers=headers)
                    response.raise_for_status()
                    try:
                        return response.json()
                    except ValueError:
                        raise RuntimeError(
                            f"API returned non-JSON data (status {response.status_code}): "
                            f"{response.text[:200]}"
                        )
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code
                if status in (401, 403):
                    raise RuntimeError(
                        "API rejected the key (401/403). Check the *_API_KEY in your .env file."
                    ) from exc
                if status == 402:
                    raise RuntimeError(
                        "Your API account has no active plan/credits (402). "
                        "Check billing on the provider's console."
                    ) from exc
                if status == 429 or status >= 500:
                    last_error = RuntimeError(
                        f"AI service busy ({status}). Waiting a few seconds and retrying..."
                    )
                    log.warning("%d from API, attempt %d/3", status, attempt + 1)
                    time.sleep(3 * (attempt + 1))
                    continue
                raise RuntimeError(f"API error {status}: {exc.response.text[:800]}") from exc
            except httpx.HTTPError as exc:
                last_error = RuntimeError(f"Network problem talking to Mistral: {exc}")
                log.warning("network error, attempt %d/3", attempt + 1)
                time.sleep(2 * (attempt + 1))
        raise last_error or RuntimeError("Could not reach Mistral API")

    def _dispatch_tool(self, call: dict) -> str:
        from .tools import registry

        name = call["function"]["name"]
        raw = call["function"].get("arguments")
        if isinstance(raw, dict):
            args = raw
        else:
            try:
                args = json.loads(raw) if raw and str(raw).strip() else {}
            except (json.JSONDecodeError, TypeError):
                return f"Error: could not parse arguments for {name}; ask the user to rephrase"
        handler = registry.get(name)
        if handler is None:
            return f"Error: unknown tool {name}"
        log.info("tool call: %s(%s)", name, args)
        try:
            return handler(**args)
        except Exception as exc:
            log.exception("tool %s failed", name)
            return f"Error: {exc}"
