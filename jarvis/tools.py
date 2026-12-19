import base64
import io
import json
import logging
import os
import shlex
import shutil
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
            "name": "get_weather",
            "description": "Get current weather and today's forecast for a city or place.",
            "parameters": {
                "type": "object",
                "properties": {"place": {"type": "string", "description": "City name, e.g. 'Delhi' or 'Mumbai'"}},
                "required": ["place"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_news",
            "description": "Get today's top news headlines, or headlines about a specific topic.",
            "parameters": {
                "type": "object",
                "properties": {"topic": {"type": "string", "description": "Optional topic, e.g. 'cricket' or 'technology'. Empty = top stories."}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "play_on_youtube",
            "description": "Open YouTube with search results for a song, artist or video so it can be played.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "What to search for, e.g. 'Imagine Dragons Believer'"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wikipedia_summary",
            "description": "Get a short encyclopedic summary of a person, place, company, or thing from Wikipedia.",
            "parameters": {
                "type": "object",
                "properties": {"topic": {"type": "string", "description": "e.g. 'Tony Stark', 'Mumbai', 'ISRO'"}},
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_definition",
            "description": "Get dictionary definitions of an English word.",
            "parameters": {
                "type": "object",
                "properties": {"word": {"type": "string"}},
                "required": ["word"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "convert_currency",
            "description": "Convert an amount between currencies at live rates (use ISO codes like USD, INR, EUR).",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "number"},
                    "from_currency": {"type": "string"},
                    "to_currency": {"type": "string"},
                },
                "required": ["amount", "from_currency", "to_currency"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "battery_status",
            "description": "Report laptop battery percentage, charging state and time remaining.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_brightness",
            "description": "Set the display brightness to a percentage (0-100).",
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
            "name": "type_text",
            "description": "Type the given text into the currently focused window, as if typed on the keyboard. Waits 1.5s so the user can focus the window first.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_alarm",
            "description": "Set an alarm for a clock time today or tomorrow. Spoken aloud when it fires.",
            "parameters": {
                "type": "object",
                "properties": {
                    "time_str": {"type": "string", "description": "24-hour clock time, e.g. '07:30' or '19:45'"},
                    "label": {"type": "string", "description": "Optional: what the alarm is for"},
                },
                "required": ["time_str"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lock_screen",
            "description": "Lock the computer immediately (user unlocks with their PIN).",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "copy_to_clipboard",
            "description": "Copy given text to the system clipboard so the user can paste it anywhere.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_clipboard",
            "description": "Read the text currently on the system clipboard.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_app",
            "description": "Close an application by name, e.g. 'chrome' or 'notepad'. Refuses to close system processes.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_screenshot",
            "description": "Capture the screen and save it as a PNG in the Pictures folder.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "Find files whose NAME contains the given text, searching the user's home folder.",
            "parameters": {
                "type": "object",
                "properties": {"pattern": {"type": "string", "description": "e.g. 'resume', 'notes', 'photo'"}},
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_pdf",
            "description": "Extract the text of a PDF file (first 20 pages).",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Path relative to home is fine"}},
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_internet",
            "description": "Check whether the internet connection is working and its latency.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_image",
            "description": "Generate an AI image from a text description and open it in the browser. Use for drawings, art, scenes, posters - anything visual.",
            "parameters": {
                "type": "object",
                "properties": {"prompt": {"type": "string", "description": "Detailed description of the image to create"}},
                "required": ["prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "internet_speed",
            "description": "Measure the real internet download speed in Mbps.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "crypto_price",
            "description": "Get the live price of a cryptocurrency (bitcoin, ethereum, dogecoin...).",
            "parameters": {
                "type": "object",
                "properties": {
                    "coin": {"type": "string", "description": "e.g. bitcoin"},
                    "currency": {"type": "string", "description": "e.g. inr or usd"},
                },
                "required": ["coin"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "morning_briefing",
            "description": "Give a full spoken briefing: date, time, weather, top news and battery. Use when the user asks for a briefing, morning report or summary of the day.",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string", "description": "Optional city for weather; defaults to the user's home city"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_air_quality",
            "description": "Get the current air quality (AQI and PM2.5) for a city.",
            "parameters": {
                "type": "object",
                "properties": {"place": {"type": "string", "description": "City name, e.g. 'Delhi'"}},
                "required": ["place"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_world_time",
            "description": "Get the current time in a city anywhere in the world.",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string", "description": "e.g. 'new york', 'london', 'tokyo'"}},
                "required": ["city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "tell_joke",
            "description": "Tell a random safe joke.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspire_me",
            "description": "Give a random motivational quote.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_task",
            "description": "Add an item to the user's to-do/homework list. Persists across restarts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "e.g. 'math homework chapter 5'"},
                    "due": {"type": "string", "description": "Optional deadline, e.g. 'Friday' or '2026-12-25'"},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "Show the user's to-do/homework list.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Remove an item from the to-do list after it is done. Matches part of the item text.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string", "description": "Part of the item text, e.g. 'math'"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_expense",
            "description": "Log a money expense with today's date.",
            "parameters": {
                "type": "object",
                "properties": {
                    "amount": {"type": "number"},
                    "category": {"type": "string", "description": "e.g. food, travel, entertainment"},
                    "note": {"type": "string"},
                },
                "required": ["amount"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spending_report",
            "description": "Summarize the user's spending over the last N days: total and by category.",
            "parameters": {
                "type": "object",
                "properties": {"days": {"type": "integer", "description": "Look back this many days (default 7)"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_password",
            "description": "Generate a strong random password and put it on the clipboard. Never include the password in the reply text.",
            "parameters": {
                "type": "object",
                "properties": {"length": {"type": "integer", "description": "8-64 characters, default 16"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "battery_alert",
            "description": "Watch the battery and speak an alert when it goes below a percentage (e.g. 20, plug in) or above one (e.g. 80, fully charged).",
            "parameters": {
                "type": "object",
                "properties": {
                    "percent": {"type": "integer", "description": "Threshold, 5-100"},
                    "when": {"type": "string", "description": "'below' or 'above' (default below)"},
                },
                "required": ["percent"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "watch_page",
            "description": "Watch a web page and announce when its content changes (e.g. results page, price page).",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "organize_downloads",
            "description": "Clean up a folder (default Downloads) by moving files into Images/Videos/Music/Documents/Archives/Installers/Others subfolders. Nothing is deleted.",
            "parameters": {
                "type": "object",
                "properties": {"folder": {"type": "string", "description": "Folder path relative to home; default Downloads"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "note_to_self",
            "description": "Save a quick timestamped note in the user's voice journal.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_lecture",
            "description": "Record the microphone for N minutes in the background and save an automatic transcript to a notes file. Use for lectures, meetings, ideas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "minutes": {"type": "number", "description": "Recording length, 0.5-60 (default 10)"},
                    "name": {"type": "string", "description": "Name for the notes file, e.g. 'physics class'"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "start_dictation",
            "description": "Live dictation: type the user's speech directly into the focused window until they pause ~3 seconds or time runs out (max 5 minutes). Tell the user to click the target window first.",
            "parameters": {
                "type": "object",
                "properties": {"minutes": {"type": "number", "description": "1-5, default 2"}},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_macro",
            "description": "Teach Jarvis a custom voice command: a phrase that runs a list of tool steps. Use when the user says 'when I say X do Y' or asks to set up a custom command.",
            "parameters": {
                "type": "object",
                "properties": {
                    "phrase": {"type": "string", "description": "The trigger phrase, e.g. 'study mode'"},
                    "steps": {
                        "type": "array",
                        "description": "Ordered steps to run",
                        "items": {
                            "type": "object",
                            "properties": {
                                "tool": {"type": "string", "description": "Name of an existing tool"},
                                "args": {"type": "object", "description": "Arguments for that tool"},
                            },
                            "required": ["tool"],
                        },
                    },
                },
                "required": ["phrase", "steps"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_macro",
            "description": "Run a saved custom command by its phrase. Call this when the user says a phrase that matches a saved macro.",
            "parameters": {
                "type": "object",
                "properties": {"phrase": {"type": "string"}},
                "required": ["phrase"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_macros",
            "description": "List saved custom voice commands.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_macro",
            "description": "Delete a saved custom command.",
            "parameters": {
                "type": "object",
                "properties": {"phrase": {"type": "string"}},
                "required": ["phrase"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "study_pomodoro",
            "description": "Coach a study session with spoken focus/break phases (Pomodoro technique).",
            "parameters": {
                "type": "object",
                "properties": {
                    "cycles": {"type": "integer", "description": "Number of focus/break cycles (default 4)"},
                    "focus": {"type": "integer", "description": "Focus minutes per cycle (default 25)"},
                    "brk": {"type": "integer", "description": "Break minutes (default 5)"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "repeat_reminder",
            "description": "Set a reminder that repeats every N minutes (water, posture, eye breaks). times=0 means until stopped.",
            "parameters": {
                "type": "object",
                "properties": {
                    "minutes": {"type": "number"},
                    "text": {"type": "string"},
                    "times": {"type": "integer", "description": "How many times (0 = until stopped)"},
                },
                "required": ["minutes", "text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "stop_recurring",
            "description": "Stop repeating reminder(s). Empty text stops all.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string", "description": "Part of the reminder text; empty = stop all"}},
                "required": [],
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
    browser: str = "default",
    home_city: str = "Delhi",
    transcriber=None,
) -> dict:
    root = Path(allowed_root).expanduser().resolve()
    blocked = {c.lower() for c in blocked_commands}
    data_dir = memory_path.parent if memory_path else root
    global DATA_DIR
    DATA_DIR = data_dir

    def _persist(fire_dt, text: str) -> dict:
        import datetime as _dt
        import json as _json

        item = {"fire": fire_dt.isoformat(), "text": text}
        path = data_dir / "scheduled.json"
        items = []
        if path.exists():
            try:
                items = _json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                items = []
        items.append(item)
        path.write_text(_json.dumps(items, indent=1), encoding="utf-8")
        return item

    def _unpersist(item: dict) -> None:
        import json as _json

        path = data_dir / "scheduled.json"
        if not path.exists():
            return
        try:
            items = _json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return
        items = [i for i in items if i != item]
        path.write_text(_json.dumps(items, indent=1), encoding="utf-8")

    # Known install paths for named browsers on Windows.
    BROWSER_PATHS = {
        "brave": [
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ],
        "chrome": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ],
        "edge": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"],
        "firefox": [r"C:\Program Files\Mozilla Firefox\firefox.exe"],
    }

    def _launch_browser(target: str) -> None:
        """Open a URL in the configured browser; fall back to system default."""
        want = str(browser or "default").strip().lower()
        if want and want != "default":
            for path in BROWSER_PATHS.get(want, []):
                if os.path.exists(path):
                    subprocess.Popen([path, target])
                    return
            exe = shutil.which(want)
            if exe:
                subprocess.Popen([exe, target])
                return
            log.warning("browser %r not found, using system default", want)
        webbrowser.open(target)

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
            _launch_browser(target)
            return f"Opened {target} in browser"
        parts = shlex.split(target)
        if parts and parts[0].lower() in blocked:
            raise ToolError(f"Command is blocked: {parts[0]}")
        exe = shutil.which(parts[0]) if parts else None
        if exe:
            subprocess.Popen([exe, *parts[1:]])
            return f"Launched {target}"
        if os.name == "nt":
            try:
                os.startfile(target)  # folders, files, registered apps
                return f"Opened {target}"
            except OSError as exc:
                raise ToolError(f"Couldn't open {target!r}: {exc}")
        subprocess.Popen(["xdg-open", target])
        return f"Launched {target}"

    def close_app(name: str) -> str:
        """Close an application by name (e.g. 'chrome', 'notepad')."""
        import psutil

        target = name.strip().lower()
        if not target:
            raise ToolError("App name is empty")
        protected = {
            "python", "pythonw", "jarvis", "explorer", "winlogon", "csrss",
            "smss", "services", "lsass", "system", "svchost", "dwm",
            "wininit", "fontdrvhost", "taskhostw",
        }
        if any(p == target or p in target for p in protected):
            raise ToolError(f"Refusing to close protected process: {target}")
        killed, errors = [], 0
        for proc in psutil.process_iter(["pid", "name"]):
            pname = (proc.info["name"] or "").lower()
            if target in pname and proc.info["pid"] != os.getpid():
                try:
                    proc.terminate()
                    killed.append(pname)
                except Exception:
                    errors += 1
        if not killed and not errors:
            return f"No running app matches {name!r}."
        msg = f"Closed {len(killed)} process(es) matching {name!r}."
        if errors:
            msg += f" ({errors} needed admin rights and were skipped.)"
        return msg

    def save_screenshot() -> str:
        """Save a screenshot PNG to the Pictures folder (no analysis)."""
        import datetime as _dt

        import pyautogui

        pics = Path.home() / "Pictures"
        pics.mkdir(exist_ok=True)
        path = pics / f"JarvisScreenshot_{_dt.datetime.now():%Y%m%d_%H%M%S}.png"
        pyautogui.screenshot().save(str(path))
        return f"Screenshot saved to {path}"

    def search_files(pattern: str) -> str:
        """Search file NAMES under the allowed root (e.g. 'resume', 'notes')."""
        needle = pattern.strip().lower().replace("*", "")
        if not needle:
            raise ToolError("Search pattern is empty")
        skip_dirs = {"appdata", "node_modules", "__pycache__", ".git", "cache", "$recycle.bin", "windows"}
        hits = []
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if not d.lower().startswith((".", "$")) and d.lower() not in skip_dirs][:60]
            for f in files:
                if needle in f.lower():
                    hits.append(os.path.join(dirpath, f))
                    if len(hits) >= 20:
                        return "\n".join(hits) + "\n(stopped at 20 matches)"
        return "\n".join(hits) or f"No files matching {pattern!r} found under {root}."

    def read_pdf(path: str) -> str:
        """Extract text from a PDF file (first 20 pages)."""
        try:
            from pypdf import PdfReader
        except ImportError:
            raise ToolError("PDF support not installed. Run: pip install pypdf")
        target = _expand_within_root(path, root)
        if not target.is_file():
            raise ToolError(f"Not a file: {target}")
        reader = PdfReader(str(target))
        text = "\n".join((page.extract_text() or "") for page in reader.pages[:20])
        return text[:4000] or "(no extractable text in this PDF)"

    def check_internet() -> str:
        """Check whether the internet is reachable and how fast."""
        import time as _time

        try:
            t0 = _time.time()
            r = httpx.head("https://www.google.com", timeout=5, follow_redirects=True)
            ms = (_time.time() - t0) * 1000
            return f"Internet is up (HTTP {r.status_code}, {ms:.0f} ms)."
        except Exception:
            return "Internet appears to be DOWN, sir."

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

    def get_weather(place: str) -> str:
        """Current weather + today's forecast via open-meteo (free, no key)."""
        codes = {
            0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
            45: "Fog", 48: "Rime fog", 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
            61: "Light rain", 63: "Rain", 65: "Heavy rain", 71: "Light snow", 73: "Snow",
            75: "Heavy snow", 80: "Rain showers", 81: "Rain showers", 82: "Violent showers",
            95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
        }
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            r = client.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": place, "count": 1})
            r.raise_for_status()
            found = r.json().get("results")
            if not found:
                raise ToolError(f"Couldn't find a place called {place!r}")
            g = found[0]
            r2 = client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": g["latitude"],
                    "longitude": g["longitude"],
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "timezone": "auto",
                },
            )
            r2.raise_for_status()
            d = r2.json()
        cur, daily = d["current"], d["daily"]
        desc = codes.get(cur["weather_code"], "Changeable")
        return (
            f"Weather in {g['name']}, {g.get('country', '')}: {desc}, {cur['temperature_2m']:.0f}C "
            f"(feels like {cur['apparent_temperature']:.0f}C), humidity {cur['relative_humidity_2m']}%, "
            f"wind {cur['wind_speed_10m']} km/h. Today: {daily['temperature_2m_min'][0]:.0f} to "
            f"{daily['temperature_2m_max'][0]:.0f}C, rain chance {daily['precipitation_probability_max'][0]}%."
        )

    def get_news(topic: str = "") -> str:
        """Top headlines (or a topic) via Google News RSS (free, no key)."""
        url = (
            f"https://news.google.com/rss/search?q={quote_plus(topic)}"
            if topic.strip()
            else "https://news.google.com/rss"
        )
        url += "?hl=en-IN&gl=IN&ceid=IN:en"
        with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            r = client.get(url)
            r.raise_for_status()
        soup = BeautifulSoup(r.text, "html.parser")
        headlines = []
        for item in soup.find_all("item")[:6]:
            title = item.find("title")
            if title:
                headlines.append("- " + title.get_text(strip=True))
        return "\n".join(headlines) or "No headlines found."

    def internet_speed() -> str:
        """Measure real download speed via Cloudflare (5 MB test)."""
        import time as _time

        try:
            t0 = _time.time()
            r = httpx.get("https://speed.cloudflare.com/__down?bytes=5000000", timeout=30)
            secs = max(_time.time() - t0, 0.01)
            mbps = len(r.content) * 8 / secs / 1e6
        except Exception as exc:
            raise ToolError(f"Speed test failed: {exc}")
        return f"Download speed: about {mbps:.0f} Mbps."

    def crypto_price(coin: str, currency: str = "inr") -> str:
        """Live crypto price (bitcoin, ethereum, dogecoin...) via CoinGecko (free)."""
        coin_id = coin.strip().lower()
        vs = currency.strip().lower()
        with httpx.Client(timeout=20) as client:
            r = client.get(
                "https://api.coingecko.com/api/v3/simple/price",
                params={"ids": coin_id, "vs_currencies": vs},
            )
            r.raise_for_status()
            d = r.json()
        if coin_id not in d:
            raise ToolError(f"Unknown coin {coin!r} - try 'bitcoin', 'ethereum' or 'dogecoin'")
        price = d[coin_id][vs]
        return f"{coin_id.capitalize()} is currently {price:,.2f} {vs.upper()}."

    def get_air_quality(place: str) -> str:
        """Air quality (PM2.5 and US AQI) for a city (free, no key)."""
        codes = {
            0: "Good", 50: "Good", 100: "Moderate", 150: "Unhealthy for sensitive groups",
            200: "Unhealthy", 300: "Very unhealthy", 500: "Hazardous",
        }
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            r = client.get("https://geocoding-api.open-meteo.com/v1/search", params={"name": place, "count": 1})
            r.raise_for_status()
            found = r.json().get("results")
            if not found:
                raise ToolError(f"Couldn't find a place called {place!r}")
            g = found[0]
            r2 = client.get(
                "https://air-quality-api.open-meteo.com/v1/air-quality",
                params={"latitude": g["latitude"], "longitude": g["longitude"], "current": "pm2_5,us_aqi"},
            )
            r2.raise_for_status()
            cur = r2.json()["current"]
        aqi = int(cur.get("us_aqi") or 0)
        band = next((v for k, v in sorted(codes.items()) if aqi <= k), "Hazardous")
        advice = " - wear a mask outside, sir" if aqi > 150 else ""
        return f"Air quality in {g['name']}: AQI {aqi} ({band}), PM2.5 {cur.get('pm2_5', 0):.0f} ug/m3{advice}."

    CITY_TIMEZONES = {
        "delhi": "Asia/Kolkata", "mumbai": "Asia/Kolkata", "kolkata": "Asia/Kolkata",
        "new york": "America/New_York", "london": "Europe/London", "tokyo": "Asia/Tokyo",
        "dubai": "Asia/Dubai", "singapore": "Asia/Singapore", "sydney": "Australia/Sydney",
        "paris": "Europe/Paris", "berlin": "Europe/Berlin", "moscow": "Europe/Moscow",
        "los angeles": "America/Los_Angeles", "chicago": "America/Chicago", "toronto": "America/Toronto",
        "hong kong": "Asia/Hong_Kong", "beijing": "Asia/Shanghai", "shanghai": "Asia/Shanghai",
    }

    def get_world_time(city: str) -> str:
        """Current time in a city anywhere in the world (offline, no API)."""
        import datetime as _dt
        from zoneinfo import ZoneInfo

        key = city.strip().lower()
        tz_name = CITY_TIMEZONES.get(key)
        if not tz_name:
            try:
                tz_name = key.replace(" ", "_") if "/" in key else f"{key}"
                ZoneInfo(tz_name)
            except Exception:
                raise ToolError(f"Unknown city {city!r} - try 'new york', 'london', 'tokyo', 'dubai'...")
        now = _dt.datetime.now(ZoneInfo(tz_name))
        return f"It is {now.strftime('%I:%M %p').lstrip('0')} on {now.strftime('%A, %d %B')} in {city.strip().title()}."

    def tell_joke() -> str:
        """A random (safe) joke."""
        r = httpx.get(
            "https://v2.jokeapi.dev/joke/Any?safe-mode&type=single,twopart",
            timeout=15,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        r.raise_for_status()
        d = r.json()
        if d.get("type") == "twopart":
            return f"{d['setup']} ... {d['delivery']}"
        return d.get("joke", "") or "I seem to have misplaced my jokes, sir."

    def inspire_me() -> str:
        """A random motivational quote."""
        r = httpx.get("https://zenquotes.io/api/random", timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        d = r.json()[0]
        return f"{d['q']} - {d['a']}"

    def morning_briefing(city: str = "") -> str:
        """Full Stark-style briefing: time, weather, headlines, battery."""
        import datetime as _dt

        now = _dt.datetime.now()
        parts = [f"It is {now.strftime('%A, %d %B')}, {now.strftime('%I:%M %p').lstrip('0')}."]
        try:
            parts.append(get_weather(city.strip() or home_city))
        except Exception as exc:
            log.warning("briefing weather failed: %s", exc)
        try:
            headlines = get_news("").splitlines()[:3]
            if headlines:
                parts.append("Top stories: " + " ".join(h.lstrip("- ") for h in headlines))
        except Exception as exc:
            log.warning("briefing news failed: %s", exc)
        try:
            parts.append(battery_status())
        except Exception:
            pass
        return " ".join(parts)

    def add_task(text: str, due: str = "") -> str:
        """Add an item to the user's to-do / homework list (persists forever)."""
        text = text.strip()
        if not text:
            raise ToolError("Task text is empty")
        line = f"- {text}" + (f" (due {due.strip()})" if due.strip() else "")
        with open(data_dir / "tasks.txt", "a", encoding="utf-8") as f:
            f.write(line + "\n")
        return f"Noted: {text}" + (f" - due {due.strip()}" if due.strip() else "")

    def list_tasks() -> str:
        """Show everything on the to-do list."""
        path = data_dir / "tasks.txt"
        if not path.exists() or not path.read_text(encoding="utf-8").strip():
            return "Your list is empty, sir."
        return "Your list:\n" + path.read_text(encoding="utf-8").strip()

    def complete_task(text: str) -> str:
        """Remove an item from the to-do list (matches part of the text)."""
        path = data_dir / "tasks.txt"
        if not path.exists():
            return "The list is already empty."
        lines = path.read_text(encoding="utf-8").splitlines()
        keep = [l for l in lines if text.strip().lower() not in l.lower()]
        removed = len(lines) - len(keep)
        path.write_text("\n".join(keep) + ("\n" if keep else ""), encoding="utf-8")
        if not removed:
            return f"Nothing matching {text!r} on the list."
        return f"Done and removed. {len(keep)} item(s) left."

    def add_expense(amount: float, category: str = "", note: str = "") -> str:
        """Log a money expense with today's date."""
        import datetime as _dt

        if amount <= 0 or amount > 1e9:
            raise ToolError("Amount must be a positive number")
        with open(data_dir / "expenses.txt", "a", encoding="utf-8") as f:
            f.write(f"{_dt.date.today()}|{amount:.2f}|{category.strip() or 'other'}|{note.strip()}\n")
        return f"Logged {amount:g} on {category.strip() or 'other'}."

    def spending_report(days: int = 7) -> str:
        """Summarize spending over the last N days, total and by category."""
        import datetime as _dt

        days = max(1, min(int(days), 365))
        cutoff = _dt.date.today() - _dt.timedelta(days=days)
        path = data_dir / "expenses.txt"
        if not path.exists():
            return "No expenses logged yet."
        total, by_cat = 0.0, {}
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                date_s, amount_s, cat, _note = line.split("|", 3)
                if _dt.date.fromisoformat(date_s) >= cutoff:
                    amt = float(amount_s)
                    total += amt
                    by_cat[cat] = by_cat.get(cat, 0.0) + amt
            except (ValueError, KeyError):
                continue
        if not total:
            return f"Nothing spent in the last {days} days. Impressive, sir."
        breakdown = ", ".join(f"{c}: {v:g}" for c, v in sorted(by_cat.items(), key=lambda kv: -kv[1]))
        return f"Last {days} days: {total:g} total. {breakdown}."

    def generate_password(length: int = 16) -> str:
        """Generate a strong random password. Copies to clipboard - the password
        is NEVER included in the reply (the reply is spoken out loud)."""
        import secrets
        import string as _string

        length = max(8, min(int(length), 64))
        alphabet = _string.ascii_letters + _string.digits + "!@#$%^&*"
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        try:
            import pyperclip

            pyperclip.copy(pw)
            return f"A {length}-character password is on your clipboard now. I will not say it aloud - paste it where you need it."
        except Exception:
            fallback = data_dir / "password.txt"
            fallback.write_text(pw + "\n", encoding="utf-8")
            return f"Clipboard unavailable - the {length}-character password is saved in {fallback} instead. I will not say it aloud."

    def battery_alert(percent: int, when: str = "below") -> str:
        """Watch the battery and speak up the moment it crosses a threshold."""
        import psutil

        target = max(5, min(100, int(percent)))
        low = when.strip().lower().startswith("bel")

        def watch():
            import time as _time

            while True:
                battery = psutil.sensors_battery()
                if battery is None:
                    return
                hit = battery.percent <= target if low else battery.percent >= target
                if hit:
                    state = "low" if low else "charged"
                    msg = f"Sir, your battery is at {battery.percent:.0f}%{' - please plug in.' if low else '. Unplugging is safe.'}"
                    print(f"\n[battery {state}] {battery.percent:.0f}%")
                    if speaker is not None:
                        try:
                            speaker.say(msg)
                        except Exception:
                            log.exception("battery alert speech failed")
                    return
                _time.sleep(60)

        threading.Thread(target=watch, daemon=True).start()
        return f"Watching the battery - I'll speak up when it goes {'below' if low else 'above'} {target}%."

    def watch_page(url: str) -> str:
        """Poll a web page every 5 minutes and announce when its content changes
        (e.g. an exam-result page)."""
        import hashlib
        import time as _time

        if not url.startswith(("http://", "https://")):
            raise ToolError("Only http(s) URLs can be watched")
        try:
            r = httpx.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=True)
            r.raise_for_status()
            digest = hashlib.md5(r.text.encode()).hexdigest()
        except Exception as exc:
            raise ToolError(f"Couldn't fetch that page: {exc}")

        def watch():
            while True:
                _time.sleep(300)
                try:
                    r2 = httpx.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=True)
                    if hashlib.md5(r2.text.encode()).hexdigest() != digest:
                        print("\n[page watch] the watched page changed")
                        if speaker is not None:
                            try:
                                speaker.say("Sir, the page you asked me to watch has just updated.")
                            except Exception:
                                pass
                        return
                except Exception:
                    continue

        threading.Thread(target=watch, daemon=True).start()
        return f"Watching {url} - I'll tell you the moment it changes. (Note: I watch it only while I'm running.)"

    def organize_downloads(folder: str = "Downloads") -> str:
        """Tidy a folder (default Downloads): move files into Images/Videos/Music/
        Documents/Archives/Installers/Others subfolders. Nothing is deleted."""
        import shutil as _shutil

        groups = {
            "Images": {"jpg", "jpeg", "png", "gif", "webp", "bmp", "svg", "heic"},
            "Videos": {"mp4", "mkv", "avi", "mov", "webm", "m4v"},
            "Music": {"mp3", "wav", "flac", "m4a", "ogg", "aac"},
            "Documents": {"pdf", "doc", "docx", "txt", "ppt", "pptx", "xls", "xlsx", "csv", "epub"},
            "Archives": {"zip", "rar", "7z", "tar", "gz"},
            "Installers": {"exe", "msi", "apk"},
        }
        base = _expand_within_root(folder, root)
        if not base.is_dir():
            raise ToolError(f"Not a folder: {base}")
        moved = 0
        for f in base.iterdir():
            if f.is_dir() or f.name.startswith(".") or f.name.startswith("~$"):
                continue
            ext = f.suffix.lower().lstrip(".")
            dest_name = next((g for g, exts in groups.items() if ext in exts), "Others")
            dest = base / dest_name
            dest.mkdir(exist_ok=True)
            target = dest / f.name
            i = 1
            while target.exists():
                target = dest / f"{f.stem}-{i}{f.suffix}"
                i += 1
            try:
                _shutil.move(str(f), str(target))
                moved += 1
            except Exception:
                continue
        return f"Organized {moved} file(s) into folders inside {base}. Nothing was deleted."

    MACROS_PATH = data_dir / "macros.json"

    def _load_macros() -> dict:
        if MACROS_PATH.exists():
            try:
                return json.loads(MACROS_PATH.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}

    def _save_macros(macros: dict) -> None:
        MACROS_PATH.write_text(json.dumps(macros, indent=1), encoding="utf-8")

    def create_macro(phrase: str, steps) -> str:
        """Teach Jarvis a custom voice command: a phrase that runs several tool steps."""
        phrase = phrase.strip().lower()
        if not phrase:
            raise ToolError("Macro phrase is empty")
        raw = steps if isinstance(steps, list) else []
        cleaned = []
        for s in raw:
            if isinstance(s, dict) and s.get("tool") in tools and s["tool"] not in {
                "create_macro", "run_macro", "delete_macro", "list_macros"
            }:
                cleaned.append({"tool": s["tool"], "args": s.get("args") or {}})
        if not cleaned:
            raise ToolError("A macro needs at least one valid, existing tool step")
        macros = _load_macros()
        macros[phrase] = cleaned
        _save_macros(macros)
        names = ", ".join(s["tool"] for s in cleaned)
        return f"Macro '{phrase}' saved ({names}). Say it anytime."

    def run_macro(phrase: str) -> str:
        """Run a saved custom command."""
        steps = _load_macros().get(phrase.strip().lower())
        if not steps:
            raise ToolError(f"No macro named {phrase!r}")
        results = []
        for s in steps:
            try:
                tools[s["tool"]](**(s.get("args") or {}))
                results.append(f"{s['tool']}: done")
            except Exception as exc:
                results.append(f"{s['tool']}: {exc}")
        return "Macro complete. " + "; ".join(results)

    def list_macros() -> str:
        """List saved custom commands."""
        macros = _load_macros()
        if not macros:
            return "No custom commands saved yet."
        return "\n".join(f"- {p}: " + ", ".join(s["tool"] for s in steps) for p, steps in macros.items())

    def delete_macro(phrase: str) -> str:
        macros = _load_macros()
        key = phrase.strip().lower()
        if key not in macros:
            return f"No macro named {phrase!r}."
        del macros[key]
        _save_macros(macros)
        return f"Macro '{phrase}' deleted."

    def study_pomodoro(cycles: int = 4, focus: int = 25, brk: int = 5) -> str:
        """Coach a study session: announces each focus/break phase out loud."""
        cycles = max(1, min(int(cycles), 12))
        focus = max(1, min(int(focus), 90))
        brk = max(1, min(int(brk), 30))

        def run():
            import time as _time

            for c in range(1, cycles + 1):
                if speaker is not None:
                    try:
                        speaker.say(f"Focus session {c} of {cycles} starts now. {focus} minutes, sir.")
                    except Exception:
                        pass
                _time.sleep(focus * 60)
                if speaker is not None:
                    try:
                        speaker.say("Focus session complete. Time to rest your eyes, sir." if c < cycles
                                    else f"All {cycles} sessions complete. Excellent work, sir.")
                    except Exception:
                        pass
                if c < cycles:
                    _time.sleep(brk * 60)

        threading.Thread(target=run, daemon=True).start()
        return f"Pomodoro coach started: {cycles} cycles of {focus} min focus, {brk} min break. I'll announce every phase."

    _recurring: list = []

    def repeat_reminder(minutes: float, text: str, times: int = 0) -> str:
        """Repeat a reminder every N minutes (water, posture, 20-20-20 eyes...).
        times=0 means keep going until stopped or Jarvis closes."""
        minutes = max(0.2, min(float(minutes), 24 * 60))
        text = text.strip()
        if not text:
            raise ToolError("Reminder text is empty")
        times = max(0, min(int(times), 100))
        entry = {"minutes": minutes, "text": text, "times": times}

        def run():
            import time as _time

            done = 0
            while entry in _recurring:
                _time.sleep(entry["minutes"] * 60)
                if entry not in _recurring:
                    return
                if speaker is not None:
                    try:
                        speaker.say(f"Reminder: {text}")
                    except Exception:
                        pass
                done += 1
                if entry["times"] and done >= entry["times"]:
                    if entry in _recurring:
                        _recurring.remove(entry)
                    return

        _recurring.append(entry)
        threading.Thread(target=run, daemon=True).start()
        how = f"every {minutes:g} minutes" + (f", {times} times" if times else ", until stopped")
        return f"Repeating reminder '{text}' {how}. Say 'stop the {text} reminder' to end it."

    def stop_recurring(text: str = "") -> str:
        """Stop repeating reminder(s). Empty text stops all of them."""
        key = text.strip().lower()
        stopped = 0
        for entry in list(_recurring):
            if not key or key in entry["text"].lower():
                if entry in _recurring:
                    _recurring.remove(entry)
                stopped += 1
        return f"Stopped {stopped} repeating reminder(s)." if stopped else "No repeating reminders matched."

    def note_to_self(text: str) -> str:
        """Timestamped voice journal (journal.txt)."""
        import datetime as _dt

        text = text.strip()
        if not text:
            raise ToolError("Note is empty")
        with open(data_dir / "journal.txt", "a", encoding="utf-8") as f:
            f.write(f"[{_dt.datetime.now():%Y-%m-%d %H:%M}] {text}\n")
        return "Noted, sir."

    def record_lecture(minutes: float = 10, name: str = "lecture") -> str:
        """Record the mic for N minutes in the background, then transcribe it to
        a notes file and announce when saved."""
        if transcriber is None:
            raise ToolError("Recording needs the voice engine loaded")
        minutes = max(0.5, min(float(minutes), 60))
        import datetime as _dt
        import time as _time

        import numpy as _np
        import sounddevice as _sd

        sample = 16000

        def run():
            frames = []

            def cb(indata, frames_n, time_info, status):
                frames.append(indata[:, 0].copy())

            try:
                with _sd.InputStream(samplerate=sample, channels=1, dtype="float32", blocksize=sample // 10, callback=cb):
                    end = _time.time() + minutes * 60
                    while _time.time() < end:
                        _time.sleep(0.2)
                audio = _np.concatenate(frames) if frames else _np.zeros(0, dtype="float32")
                text = transcriber.transcribe(audio, sample)
                safe = "".join(c for c in (name.strip() or "lecture") if c.isalnum() or c in "-_ ").strip().replace(" ", "_") or "lecture"
                out = data_dir / f"notes-{safe}.txt"
                header = f"Lecture notes - {minutes:g} min, recorded {_dt.datetime.now():%Y-%m-%d %H:%M}\n\n"
                out.write_text(header + (text or "(nothing intelligible captured)"), encoding="utf-8")
                words = len(text.split()) if text else 0
                log.info("lecture saved: %s (%d words)", out, words)
                if speaker is not None:
                    try:
                        speaker.say(f"Recording finished, sir. {words} words saved to your notes.")
                    except Exception:
                        pass
            except Exception:
                log.exception("lecture recording failed")
                if speaker is not None:
                    try:
                        speaker.say("Sir, the recording failed. Check the console.")
                    except Exception:
                        pass

        threading.Thread(target=run, daemon=True).start()
        return f"Recording for {minutes:g} minutes, sir. Speak freely - I'll save the transcript when done."

    def start_dictation(minutes: float = 2) -> str:
        """Type your speech directly into the focused window, live, until you
        pause for ~3 seconds or time runs out. Click the window first."""
        import time as _time

        import numpy as _np
        import pyautogui
        import sounddevice as _sd

        if transcriber is None:
            raise ToolError("Dictation needs the voice engine loaded")
        minutes = max(0.5, min(float(minutes), 5))
        sample = 16000
        words = 0
        with _sd.InputStream(samplerate=sample, channels=1, dtype="float32", blocksize=1600) as stream:
            buffer: list = []
            quiet = 0
            idle = 0
            end = _time.time() + minutes * 60
            while _time.time() < end:
                data, _ = stream.read(1600)  # 100 ms
                chunk = data[:, 0]
                peak = float(_np.abs(chunk).max())
                if peak > 0.02:
                    buffer.append(chunk.copy())
                    quiet = 0
                    idle = 0
                elif buffer:
                    quiet += 1
                    if quiet >= 30:  # ~3 s of silence = end of segment
                        audio = _np.concatenate(buffer)
                        text = transcriber.transcribe(audio, sample)
                        if text and text.strip():
                            pyautogui.typewrite(text.strip() + " ", interval=0.005)
                            words += len(text.split())
                        buffer, quiet = [], 0
                else:
                    idle += 1
                    if idle >= 100:  # ~10 s idle -> stop early
                        break
        return f"Dictation complete - {words} words typed into the focused window."

    def generate_image(prompt: str) -> str:
        """Generate an AI image from a text description (free, no key) and open it."""
        prompt = prompt.strip()
        if not prompt:
            raise ToolError("Image description is empty")
        url = f"https://image.pollinations.ai/prompt/{quote_plus(prompt)}?width=1024&height=1024&nologo=true"
        _launch_browser(url)
        return f"Painting {prompt!r} - it appears in your browser in a few seconds."

    def play_on_youtube(query: str) -> str:
        """Find the best match for a song/video and open it PLAYING on YouTube."""
        try:
            result = subprocess.run(
                [sys.executable, "-m", "yt_dlp", "--no-warnings", "--get-id",
                 "--default-search", "ytsearch1", query],
                capture_output=True,
                text=True,
                timeout=60,
            )
            video_id = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
            if video_id and len(video_id) == 11 and result.returncode == 0:
                _launch_browser(f"https://www.youtube.com/watch?v={video_id}")
                return f"Playing {query!r} on YouTube now."
        except Exception as exc:
            log.warning("yt-dlp search failed: %s", exc)
        _launch_browser(f"https://www.youtube.com/results?search_query={quote_plus(query)}")
        return f"Couldn't find the video directly - opened YouTube search for {query!r} instead."

    def wikipedia_summary(topic: str) -> str:
        """Short summary of a person/place/thing from Wikipedia (free)."""
        title = quote_plus(topic.strip().replace(" ", "_"))
        with httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
            r = client.get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title}")
            r.raise_for_status()
            d = r.json()
        if d.get("type") == "disambiguation":
            return f"{d.get('title', topic)} is ambiguous - tell me which one you mean. {d.get('extract', '')[:400]}"
        extract = d.get("extract") or ""
        if not extract:
            raise ToolError(f"No Wikipedia article found for {topic!r}")
        return f"{d.get('title', topic)}: {extract[:900]}"

    def get_definition(word: str) -> str:
        """Dictionary definition(s) of an English word (free dictionaryapi.dev)."""
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            r = client.get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote_plus(word.strip())}")
            if r.status_code == 404:
                return f"No dictionary entry found for {word!r}."
            r.raise_for_status()
            entries = r.json()
        out = []
        for entry in entries[:2]:
            for meaning in entry.get("meanings", [])[:2]:
                for definition in meaning.get("definitions", [])[:2]:
                    out.append(f"{word} ({meaning.get('partOfSpeech', '?')}): {definition.get('definition', '')}")
        return "\n".join(out[:4]) or f"No definition found for {word!r}."

    def convert_currency(amount: float, from_currency: str, to_currency: str) -> str:
        """Live currency conversion via open.er-api.com (free, no key)."""
        base = from_currency.strip().upper()[:3]
        target = to_currency.strip().upper()[:3]
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            r = client.get(f"https://open.er-api.com/v6/latest/{base}")
            r.raise_for_status()
            d = r.json()
        rate = (d.get("rates") or {}).get(target)
        if not rate:
            raise ToolError(f"Unknown currency code: {from_currency!r} or {to_currency!r} (use codes like USD, INR, EUR)")
        return f"{amount:g} {base} = {amount * rate:,.2f} {target} (rate {rate:,.4f})"

    def battery_status() -> str:
        """Laptop battery percentage and charging state."""
        import psutil

        battery = psutil.sensors_battery()
        if battery is None:
            return "No battery detected - this machine runs on mains power."
        state = "charging" if battery.power_plugged else "on battery"
        secs = battery.secsleft if battery.secsleft and battery.secsleft > 0 else None
        time_left = f", about {secs // 3600}h {(secs % 3600) // 60:02d}m left" if secs else ""
        return f"Battery at {battery.percent:.0f}%, {state}{time_left}."

    def set_brightness(percent: int) -> str:
        """Set the display brightness (0-100)."""
        if not (0 <= percent <= 100):
            raise ToolError("Brightness must be 0-100")
        try:
            import screen_brightness_control as sbc
        except ImportError:
            raise ToolError("Brightness control not installed. Run: pip install screen-brightness-control")
        sbc.set_brightness(percent)
        return f"Brightness set to {percent}%."

    def type_text(text: str) -> str:
        """Type text into whatever window is focused (as if typed on the keyboard)."""
        import time as _time

        import pyautogui

        _time.sleep(1.5)  # give the user a moment to focus the right window
        pyautogui.typewrite(text, interval=0.02)
        return f"Typed {len(text)} characters into the focused window."

    def set_alarm(time_str: str, label: str = "") -> str:
        """Set an alarm at a clock time (HH:MM, 24h). Spoken when it fires."""
        import datetime as _dt

        try:
            hour, minute = [int(p) for p in time_str.strip().split(":")[:2]]
        except (ValueError, IndexError):
            raise ToolError("Time must look like '07:30' or '19:45' (24-hour clock)")
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ToolError("Hour must be 0-23 and minute 0-59")
        now = _dt.datetime.now()
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += _dt.timedelta(days=1)
        delta_min = (target - now).total_seconds() / 60
        text = label.strip() or f"It is {hour:02d}:{minute:02d}, sir."

        def fire():
            print(f"\n[alarm] {text}")
            log.info("alarm fired: %s", text)
            _unpersist(item)
            if speaker is not None:
                try:
                    speaker.say(f"Alarm, sir. {text}")
                except Exception:
                    log.exception("alarm speech failed")

        item = _persist(target, f"Alarm: {text}")
        timer = threading.Timer((target - now).total_seconds(), fire)
        timer.daemon = True
        timer.start()
        log.info("alarm set for %02d:%02d", hour, minute)
        return f"Alarm set for {hour:02d}:{minute:02d} ({delta_min:.0f} minutes from now)."

    def lock_screen() -> str:
        """Lock the computer (Windows). User unlocks with their PIN."""
        if os.name != "nt":
            raise ToolError("Locking the screen only works on Windows.")
        import ctypes

        ok = ctypes.windll.user32.LockWorkStation()
        if not ok:
            raise ToolError("Windows refused to lock the workstation")
        return "Screen locked."

    def copy_to_clipboard(text: str) -> str:
        """Put text on the Windows clipboard."""
        try:
            import pyperclip
        except ImportError:
            raise ToolError("Clipboard not installed. Run: pip install pyperclip")
        pyperclip.copy(text)
        return f"Copied {len(text)} characters to the clipboard."

    def read_clipboard() -> str:
        """Read whatever text is currently on the clipboard."""
        try:
            import pyperclip
        except ImportError:
            raise ToolError("Clipboard not installed. Run: pip install pyperclip")
        content = pyperclip.paste() or ""
        if not content.strip():
            return "The clipboard is empty."
        return f"Clipboard contains: {content[:1000]}"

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
            _unpersist(item)
            if speaker is not None:
                try:
                    speaker.say(msg)
                except Exception:
                    log.exception("reminder speech failed")

        import datetime as _dt

        item = _persist(_dt.datetime.now() + _dt.timedelta(minutes=minutes), f"Reminder: {text}")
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
        "web_search": web_search,
        "fetch_url": fetch_url,
        "play_pause": play_pause,
        "next_track": next_track,
        "prev_track": prev_track,
        "volume_set": volume_set,
        "remember": remember,
        "system_stats": system_stats,
        "set_reminder": set_reminder,
        "get_weather": get_weather,
        "get_news": get_news,
        "play_on_youtube": play_on_youtube,
        "wikipedia_summary": wikipedia_summary,
        "get_definition": get_definition,
        "convert_currency": convert_currency,
        "battery_status": battery_status,
        "set_brightness": set_brightness,
        "type_text": type_text,
        "set_alarm": set_alarm,
        "lock_screen": lock_screen,
        "copy_to_clipboard": copy_to_clipboard,
        "read_clipboard": read_clipboard,
        "close_app": close_app,
        "save_screenshot": save_screenshot,
        "search_files": search_files,
        "read_pdf": read_pdf,
        "check_internet": check_internet,
        "generate_image": generate_image,
        "internet_speed": internet_speed,
        "crypto_price": crypto_price,
        "morning_briefing": morning_briefing,
        "get_air_quality": get_air_quality,
        "get_world_time": get_world_time,
        "tell_joke": tell_joke,
        "inspire_me": inspire_me,
        "add_task": add_task,
        "list_tasks": list_tasks,
        "complete_task": complete_task,
        "add_expense": add_expense,
        "spending_report": spending_report,
        "generate_password": generate_password,
        "battery_alert": battery_alert,
        "watch_page": watch_page,
        "organize_downloads": organize_downloads,
        "note_to_self": note_to_self,
        "record_lecture": record_lecture,
        "start_dictation": start_dictation,
        "create_macro": create_macro,
        "run_macro": run_macro,
        "list_macros": list_macros,
        "delete_macro": delete_macro,
        "study_pomodoro": study_pomodoro,
        "repeat_reminder": repeat_reminder,
        "stop_recurring": stop_recurring,
    }
    if vision_enabled:
        tools["take_screenshot"] = take_screenshot
    return tools


registry: dict = {}
DATA_DIR = None


def resume_scheduled(speaker=None) -> None:
    """After a restart: re-arm reminders/alarms that haven't fired yet, and
    speak any that were missed while Jarvis was closed."""
    import datetime as _dt
    import json as _json

    if DATA_DIR is None:
        return
    path = DATA_DIR / "scheduled.json"
    if not path.exists():
        return
    try:
        items = _json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return
    if not items:
        return
    now = _dt.datetime.now()
    remaining, missed = [], []
    for item in items:
        try:
            fire = _dt.datetime.fromisoformat(item["fire"])
        except (KeyError, ValueError):
            continue
        if fire <= now:
            missed.append(item["text"])
        else:
            remaining.append(item)

            def make_fire(it=item):
                def fire():
                    print(f"\n[scheduled] {it['text']}")
                    _unpersist_item(it)
                    if speaker is not None:
                        try:
                            speaker.say(it["text"])
                        except Exception:
                            log.exception("scheduled speech failed")
                return fire

            threading.Timer((fire - now).total_seconds(), make_fire()).start()
    path.write_text(_json.dumps(remaining, indent=1), encoding="utf-8")
    if missed:
        msg = "While I was offline, you missed: " + "; ".join(missed)
        print(f"\n[missed while offline] {msg}")
        if speaker is not None:
            try:
                speaker.say(msg)
            except Exception:
                pass
    if remaining or missed:
        print(f"[schedule] {len(remaining)} pending, {len(missed)} missed while offline.")


def _unpersist_item(item: dict) -> None:
    import json as _json

    if DATA_DIR is None:
        return
    path = DATA_DIR / "scheduled.json"
    if not path.exists():
        return
    try:
        items = _json.loads(path.read_text(encoding="utf-8"))
        items = [i for i in items if i != item]
        path.write_text(_json.dumps(items, indent=1), encoding="utf-8")
    except Exception:
        pass


def available_spec() -> list[dict]:
    """TOOLS_SPEC filtered down to tools actually registered right now."""
    return [t for t in TOOLS_SPEC if t["function"]["name"] in registry]
