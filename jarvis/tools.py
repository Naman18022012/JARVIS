import json
import logging
import os
import shlex
import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from .media import next_track, play_pause, prev_track, volume_set

log = logging.getLogger("jarvis.tools")

TOOLS_SPEC = [
    {
        "type": "function",
        "function": {
            "name": "play_pause",
            "description": "Toggle play/pause for whatever media is playing (YouTube Music, Spotify, etc.).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "next_track",
            "description": "Skip to the next track in the current media player.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "prev_track",
            "description": "Go back to the previous track in the current media player.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "volume_set",
            "description": "Set the system volume to a percentage (0-100).",
            "parameters": {
                "type": "object",
                "properties": {"percent": {"type": "integer", "description": "0 to 100"}},
                "required": ["percent"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": "Permanently remember a fact about the user (name, preferences, instructions). Persists across restarts.",
            "parameters": {
                "type": "object",
                "properties": {"fact": {"type": "string"}},
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files and folders in a directory.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Directory path, relative to the user's home is fine"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file and return its content (capped at 4000 chars).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Create or overwrite a text file with the given content.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open an application or URL on the user's desktop (e.g. 'firefox', 'code', 'https://youtube.com').",
            "parameters": {
                "type": "object",
                "properties": {"target": {"type": "string"}},
                "required": ["target"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the web and return the top result snippets.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_url",
            "description": "Fetch a web page and return its readable text (capped at 4000 chars).",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
]


class ToolError(Exception):
    pass


def _expand_within_root(path: str, allowed_root: Path) -> Path:
    candidate = (allowed_root / os.path.expanduser(path).replace("~", "", 1) if path.startswith("~") else allowed_root / path).resolve()
    if not (candidate == allowed_root or allowed_root in candidate.parents):
        raise ToolError(f"Path escapes the allowed root ({allowed_root}): {path}")
    return candidate


def make_registry(allowed_root: str, blocked_commands: list[str], memory_path: Path | None = None) -> dict:
    root = Path(allowed_root).expanduser().resolve()
    blocked = {c.lower() for c in blocked_commands}

    def remember(fact: str) -> str:
        if memory_path is None:
            raise ToolError("Memory is not configured")
        with open(memory_path, "a", encoding="utf-8") as f:
            f.write(f"- {fact}\n")
        return f"Remembered: {fact}"

    def list_files(path: str) -> str:
        target = _expand_within_root(path, root)
        if not target.is_dir():
            raise ToolError(f"Not a directory: {target}")
        entries = sorted(target.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        lines = [f"{'d' if e.is_dir() else 'f'}  {e.name}" for e in entries[:100]]
        return "\n".join(lines) or "(empty)"

    def read_file(path: str) -> str:
        target = _expand_within_root(path, root)
        if not target.is_file():
            raise ToolError(f"Not a file: {target}")
        return target.read_text(errors="replace")[:4000]

    def write_file(path: str, content: str) -> str:
        target = _expand_within_root(path, root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        return f"Wrote {len(content)} chars to {target}"

    def open_app(target: str) -> str:
        if target.lower().startswith(("http://", "https://")):
            webbrowser.open(target)
            return f"Opened {target} in browser"
        parts = shlex.split(target)
        if parts and parts[0].lower() in blocked:
            raise ToolError(f"Command is blocked: {parts[0]}")
        subprocess.Popen(["xdg-open", target] if not parts else parts)
        return f"Launched {target}"

    def web_search(query: str) -> str:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        }
        with httpx.Client(timeout=20, follow_redirects=True, headers=headers) as client:
            response = client.get(f"https://html.duckduckgo.com/html/?q={quote_plus(query)}")
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser")
            results = []
            for result in soup.select(".result")[:5]:
                title_el = result.select_one(".result__title")
                snippet_el = result.select_one(".result__snippet")
                link_el = result.select_one("a.result__a")
                if title_el and link_el:
                    results.append(f"- {title_el.get_text(strip=True)}\n  {link_el.get('href', '')}\n  {snippet_el.get_text(strip=True) if snippet_el else ''}")
            if not results:
                response = client.get(f"https://lite.duckduckgo.com/lite/?q={quote_plus(query)}")
                response.raise_for_status()
                soup = BeautifulSoup(response.text, "html.parser")
                for link_el in soup.select("a.result-link")[:5]:
                    snippet = link_el.find_parent("tr")
                    snippet = snippet.find_next_sibling("tr") if snippet else None
                    snippet_text = snippet.get_text(strip=True) if snippet else ""
                    results.append(f"- {link_el.get_text(strip=True)}\n  {link_el.get('href', '')}\n  {snippet_text}")
        return "\n".join(results) or "No results found."

    def fetch_url(url: str) -> str:
        if not url.startswith(("http://", "https://")):
            raise ToolError("Only http(s) URLs are allowed")
        with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            response = client.get(url)
            response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer"]):
            tag.decompose()
        return " ".join(soup.get_text().split())[:4000]

    return {
        "list_files": list_files,
        "read_file": read_file,
        "write_file": write_file,
        "open_app": open_app,
        "web_search": web_search,
        "fetch_url": fetch_url,
        "play_pause": play_pause,
        "next_track": next_track,
        "prev_track": prev_track,
        "volume_set": volume_set,
        "remember": remember,
    }


registry: dict = {}
