# Build JARVIS From Scratch (Windows, 10 Minutes)

A complete beginner's guide. No GitHub account needed, no paid services, everything free.

---

## What You Need

- Windows 10 or 11 laptop/PC with a working microphone
- Internet connection
- ~2 GB free disk space

---

## Step 1 — Download Jarvis

1. Go to **https://github.com/Naman18022012/JARVIS**
2. Click the green **`<> Code`** button → **Download ZIP**
3. Extract the ZIP to a simple folder, e.g. **`C:\Jarvis`**
   (Avoid paths with weird characters; `Downloads` is fine.)

---

## Step 2 — Install Python 3.12

1. Go to **https://www.python.org/downloads/**
2. Download **Python 3.12** and run the installer
3. **IMPORTANT:** tick the box **"Add python.exe to PATH"** on the first screen
4. Click Install

Check it worked: open **Command Prompt** (Start → type `cmd`) and run:
```
python --version
```
You should see `Python 3.12.x`. If it says "Python was not found", re-run the
installer and tick "Add to PATH".

---

## Step 3 — Set Up Jarvis's Folder

In Command Prompt:
```
cd C:\Jarvis
python -m venv .venv
.venv\Scripts\activate
```
After the last command, your prompt should start with `(.venv)`.

> Do steps 3 onward **with `(.venv)` showing** every time you use Jarvis.

---

## Step 4 — Install the Libraries

```
pip install -r requirements.txt
```
Takes a few minutes.

---

## Step 5 — Get a Free Brain (Gemini API Key)

1. Go to **https://aistudio.google.com/apikey**
2. Sign in with any Google account
3. Click **Create API key** → copy it (starts with `AIza...`)

Now create the key file. Still in the `(.venv)` command prompt:
```
copy .env.example .env
notepad .env
```
Replace the placeholder with your real key so the line reads:
```
GEMINI_API_KEY=AIza...your...key...here
```
Save and close Notepad. **Never share this file with anyone.**

---

## Step 6 — Download the Voice Models

```
python -m jarvis.get_models
```
Downloads ~1 GB with live progress. Wait until it says **ALL MODELS READY**.
Do not close the window mid-download — if a download gets interrupted,
delete the `models` folder and run this again.

---

## Step 7 — Pick Your Microphone

```
python -m jarvis.check_mic
```
It scans every mic and shows which ones actually HEAR YOU (look for high peak numbers).
When you find a good one (usually "Microphone Array" or your headset):
```
python -m jarvis.check_mic <number> save
```
This locks your mic into the config so it keeps working after replugs.

---

## Step 8 — Wake Him Up

```
python -m jarvis.voice_main
```
First boot: you'll hear the greeting. Watch the live line
`[wake word score: 0.xx / needs 0.50]` — say **"hey Jarvis"** and watch the score
jump. When it crosses 0.50, he's listening to your question.

To stop him: press `Ctrl+C`.

---

## Step 9 (Optional) — Auto-Start on Boot

1. Press `Win + R`, type `shell:startup`, press Enter
2. In that folder, create a file **`Jarvis.bat`** with this content
   (adjust the path if yours is different):

```bat
@echo off
cd /d "C:\Jarvis"
call .venv\Scripts\activate
python -m jarvis.voice_main
```

Now Jarvis greets you every time you log in.

---

## Getting Updates Later

You don't need a GitHub account. Just run:
```
python update.py
```
It downloads the latest code and updates everything **except** your personal
files (`.env`, memory, models, journal/notes).

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `Python was not found` | You forgot `.venv\Scripts\activate` or PATH wasn't ticked in Step 2 |
| Wake score stays 0.00 | Wrong mic — run `python -m jarvis.check_mic` and save a mic that shows a big peak when you speak |
| `[heard X.Xs of audio ... couldn't transcribe]` | Speak up, get closer to the mic |
| `Variable 'decoder/embeddings/weight' has an invalid payload size` (or any model crash) | A model download got corrupted: delete the `models` folder and re-run `python -m jarvis.get_models` |
| No internet errors at startup | His nice voice and smart brain need internet; check Wi-Fi |
| Answers feel slow | Normal on first question of a session; afterwards ~5-10 s |
| He misunderstands words | Get closer to the mic, or try a headset mic |

---

## What He Can Do (Out of the Box)

Say **"hey Jarvis"**, then:
- Ask anything (general knowledge, homework, ideas)
- "open chrome" / "open youtube.com" — launches apps and sites
- "play pause" / "next track" / "set volume to 40" — media control
- "list files in Downloads" / "read notes.txt" — file access
- "search the web for best budget laptops"
- "remember that my exam is on Friday" — permanent memory
- "take a screenshot and tell me what's on it" (opt-in, see `config.yaml` → `tools.vision`)

---

## Personalize

Open `config.yaml` in Notepad:
- `tts.greeting:` — what he says on startup
- `tts.voice:` — try `en-IN-PrabhatNeural` for an Indian English voice
- `wake_word.threshold:` — lower to `0.4` if he misses you, raise to `0.6` if he wakes by accident
- `tools.browser:` — which browser links and songs open in (`brave` by default; also `chrome`, `edge`, `firefox`)
- `tools.vision:` — set `true` to let him see your screen (off by default)

Have fun, sir. 🫡
