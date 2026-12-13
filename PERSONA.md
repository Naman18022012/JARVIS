# Persona & Memory

Jarvis has two personalization layers, both surviving restarts:

## `persona.md` — who Jarvis is

Create this file in the project root to override/add personality instructions.
It is injected as part of the system prompt on every message.

Example:

```markdown
# How to behave
- Address the user as "Mr. Stark"
- Keep answers under 3 sentences unless asked for detail
- Always speak in a calm, slightly sarcastic tone
- Prefer metric units
```

## `memory.txt` — what Jarvis knows about you

You never edit this by hand. Say any of these out loud:

- "Hey Jarvis, **remember that** my name is Ankit" → he calls the `remember` tool
- "Hey Jarvis, remember I hate spoilers"
- "Hey Jarvis, remember my mom's birthday is March 3rd"

Each remembered fact is appended to `memory.txt` and loaded into every future
conversation — including after a full restart. To wipe his long-term memory,
delete `memory.txt`.

## Quick test

1. `python -m jarvis.main`
2. Type: `remember that my name is Mr. Starl`
3. Type: `reset`
4. Type: `what is my name?` → he answers "Mr. Starl"
