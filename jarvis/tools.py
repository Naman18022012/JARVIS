import base64
import io
import json
import logging
import os
import shlex
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

import httpx
from bs4 import BeautifulSoup

from .media import next_track, play_pause, prev_track, volume_set

log = logging.getLogger("jarvis.tools")

# Known install locations on Windows, checked in order (first hit wins).
BROWSER_PATHS = {
    "brave": [
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
    ],
    "chrome": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ],
    "edge": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"],
    "firefox": [r"C:\Program Files\Mozilla Firefox\firefox.exe"],
}


def _launch_browser(url: str, browser: str = "brave") -> str:
    """Open a URL in the user's chosen browser (default: Brave)."""
    for exe in BROWSER_PATHS.get(browser.lower(), []):
        if os.path.isfile(exe):
            subprocess.Popen([exe, "--new-window", url])
            return f"Opened in {browser}: {url}"
    webbrowser.open(url)
    return f"Opened {url} (default browser)"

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
            "name": "take_screenshot",
            "description": "Capture the user's screen and answer a question about what is visible on it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "What to look for or explain about the screen. Empty = describe the screen.",
                    }
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "system_stats",
            "description": "Report CPU, RAM, disk and network usage of this computer.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_reminder",
            "description": "Set a reminder that will be spoken out loud after the given number of minutes.",
            "parameters": {
                "type": "object",
                "properties": {
                    "minutes": {"type": "number", "description": "Minutes from now (0.1 to 1440)."},
                    "text": {"type": "string", "description": "What to remind the user about."},
                },
                "required": ["minutes", "text"],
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
            "name": "play_on_youtube",
            "description": "Find and actually PLAY a song or video on YouTube in the user's browser (resolves the exact video, opens it so it starts playing automatically). Use this whenever the user says 'play ...'.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Song/video to find, e.g. 'believer imagine dragons'"}},
                "required": ["query"],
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


def make_registry(
    allowed_root: str,
    blocked_commands: list[str],
    memory_path: Path | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    speaker=None,
    vision_enabled: bool = False,
    browser: str = "brave",
) -> dict:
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
            return _launch_browser(target, browser)
        parts = shlex.split(target)
        if parts and parts[0].lower() in blocked:
            raise ToolError(f"Command is blocked: {parts[0]}")
        subprocess.Popen(["xdg-open", target] if not parts else parts)
        return f"Launched {target}"

    def play_on_youtube(query: str) -> str:
        query = (query or "").strip()
        if not query:
            raise ToolError("query is empty")
        video_id = None
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "yt_dlp", "--no-warnings", "--get-id", "--default-search", "ytsearch1", query],
                capture_output=True,
                text=True,
                timeout=45,
            )
            for line in (proc.stdout or "").splitlines():
                line = line.strip()
                if len(line) == 11 and line.isalnum():
                    video_id = line
                    break
        except Exception as exc:
            log.warning("yt-dlp lookup failed: %s", exc)
        if video_id:
            return _launch_browser(f"https://www.youtube.com/watch?v={video_id}", browser)
        # Fallback: open the search page (user presses play)
        return _launch_browser(f"https://www.youtube.com/results?search_query={quote_plus(query)}", browser)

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

    def take_screenshot(question: str) -> str:
        import pyautogui

        if not api_key or not base_url or not model:
            raise ToolError("Vision is not configured (missing API key/base URL/model)")
        img = pyautogui.screenshot().convert("RGB")
        img.thumbnail((1280, 1280))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70)
        b64 = base64.b64encode(buf.getvalue()).decode()
        body = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": question.strip() or "Describe concisely what is on this computer screen.",
                        },
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    ],
                }
            ],
        }
        headers = {"Authorization": f"Bearer {api_key}"}
        with httpx.Client(timeout=60) as client:
            response = client.post(base_url, json=body, headers=headers)
            response.raise_for_status()
            data = response.json()
        text = data["choices"][0]["message"].get("content") or ""
        if not text.strip():
            raise ToolError("Vision returned an empty answer")
        return text

    def system_stats() -> str:
        import psutil

        cpu = psutil.cpu_percent(interval=0.5)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage(os.path.expanduser("~")[:3] if os.name == "nt" else "/")
        net = psutil.net_io_counters()
        return (
            f"CPU: {cpu}% used. "
            f"RAM: {mem.percent}% used ({mem.available / 1e9:.1f} GB available). "
            f"Disk (C:): {disk.percent}% used ({disk.free / 1e9:.1f} GB free). "
            f"Network since boot: sent {net.bytes_sent / 1e9:.2f} GB, received {net.bytes_recv / 1e9:.2f} GB."
        )

    def set_reminder(minutes: float, text: str) -> str:
        if not (0.1 <= minutes <= 24 * 60):
            raise ToolError("minutes must be between 0.1 and 1440")
        text = text.strip()
        if not text:
            raise ToolError("reminder text is empty")

        def fire():
            msg = f"Reminder: {text}"
            print(f"\n[reminder] {text}")
            log.info("reminder fired: %s", text)
            if speaker is not None:
                try:
                    speaker.say(msg)
                except Exception:
                    log.exception("reminder speech failed")

        timer = threading.Timer(minutes * 60, fire)
        timer.daemon = True
        timer.start()
        log.info("reminder set: %s in %s minutes", text, minutes)
        return f"Reminder set for {minutes:g} minutes from now."

    tools = {
        "list_files": list_files,
        "read_file": read_file,
        "write_file": write_file,
        "open_app": open_app,
        "play_on_youtube": play_on_youtube,
        "web_search": web_search,
        "fetch_url": fetch_url,
        "play_pause": play_pause,
        "next_track": next_track,
        "prev_track": prev_track,
        "volume_set": volume_set,
        "remember": remember,
        "system_stats": system_stats,
        "set_reminder": set_reminder,
    }
    if vision_enabled:
        tools["take_screenshot"] = take_screenshot
    return tools


registry: dict = {}


def available_spec() -> list[dict]:
    """TOOLS_SPEC filtered down to tools actually registered right now."""
    return [t for t in TOOLS_SPEC if t["function"]["name"] in registry]
