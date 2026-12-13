# Jarvis

A personal, voice-first AI assistant inspired by Tony Stark's J.A.R.V.I.S.

- **Brain:** Mistral API (with tool calling) — swap to Ollama later via one config change
- **Ears:** faster-whisper (local speech-to-text)
- **Voice:** Piper (local text-to-speech)
- **Wake word:** openWakeWord ("hey jarvis")
- **Hands:** safe whitelisted tools — files, apps, web search

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add your MISTRAL_API_KEY

# Phase 1: text mode (no mic needed)
python -m jarvis.main

# Phase 3: voice mode
python -m jarvis.voice_main
```

## Config

Edit `config.yaml`:

```yaml
llm:
  provider: mistral          # mistral | ollama
  model: mistral-small-latest
tts:
  voice: en_US-amy-medium    # piper voice
wake_word:
  enabled: true
tools:
  allowed_root: "~"          # file tools can never touch paths outside this
```

## Safety model

The LLM never runs raw shell commands. It can only call named, whitelisted tools,
and file tools refuse any path that escapes `tools.allowed_root`. Every tool call
is logged to `jarvis.log`.

## Hardware notes

Runs fine on a CPU-only laptop. Since your machine is plugged in 24/7, it is a
good always-on host: keep `voice_main.py` running and Jarvis will wait for
"hey jarvis" indefinitely. If you ever want it fully offline, set
`llm.provider: ollama` (needs 8 GB+ VRAM for a small model).
