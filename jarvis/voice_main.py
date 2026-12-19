import logging
import time
import traceback

from .wakeword import WakeWordListener, find_device_by_name

from .config import api_key, load_config
from .llm import LLMClient
from .main import build_client
from .stt import SAMPLE_RATE, Transcriber
from .tools import available_spec, resume_scheduled
from .tts import Speaker
from .wakeword import WakeWordListener

logging.basicConfig(
    filename="jarvis.log",
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
log = logging.getLogger("jarvis.voice_main")

HALLUCINATIONS = {"you", "thank you", "thanks for watching", "bye", "okay", "ok", "um", "uh", "hmm", "."}


def is_hallucination(text: str) -> bool:
    return text.lower().strip(" .!?,") in HALLUCINATIONS


def reply_loop(client: LLMClient, transcriber: Transcriber, speaker: Speaker, user_text: str, utterance_audio=None) -> None:
    print(f"you      > {user_text}")
    log.info("user: %s", user_text)
    if user_text.lower() in {"exit", "goodbye", "shut down", "power down"}:
        speaker.say("Going offline. Goodbye, sir.")
        raise KeyboardInterrupt
    t0 = time.time()
    try:
        reply = client.chat(user_text, available_spec())
    except Exception:
        traceback.print_exc()
        reply = "Problem: something went wrong talking to my brain. Check the console."
    print(f"[brain: {time.time() - t0:.1f}s]")
    if not reply.strip():
        reply = "I got your message but drew a blank. Try rephrasing?"
    print(f"jarvis   > {reply}\n")
    log.info("reply: %s", reply)
    t0 = time.time()
    try:
        speaker.say(reply)
    except Exception:
        traceback.print_exc()
    print(f"[voice: {time.time() - t0:.1f}s]")


def _auto_greeting() -> str:
    """Time-aware boot greeting, like a real butler."""
    import datetime

    now = datetime.datetime.now()
    if 5 <= now.hour < 12:
        part = "Good morning"
    elif 12 <= now.hour < 17:
        part = "Good afternoon"
    else:
        part = "Good evening"
    return f"{part}, Mr. Stark. It is {now.strftime('%I:%M %p').lstrip('0')}. All systems are online."


def main() -> None:
    cfg = load_config()
    print("Loading voice models (first run downloads them)...")
    speaker = Speaker(cfg["tts"]["voice"], cfg["tts"].get("piper_voice", "en_US-amy-medium"))
    transcriber = Transcriber(cfg["stt"]["model"])
    client: LLMClient = build_client(cfg, speaker=speaker, transcriber=transcriber)
    try:
        resume_scheduled(speaker)
    except Exception:
        traceback.print_exc()
    ww_cfg = cfg["wake_word"]
    mic_cfg = cfg.get("mic", {})
    mic_device = mic_cfg.get("device")
    if mic_cfg.get("name"):
        named = find_device_by_name(mic_cfg["name"])
        if named is not None:
            mic_device = named
            print(f"Using your saved mic: {mic_cfg['name']}")
        else:
            print(f"Saved mic '{mic_cfg['name']}' not found right now; using system default.")
            mic_device = None
    wake_phrase = ww_cfg.get("name", "hey jarvis")
    listener = (
        WakeWordListener(
            threshold=ww_cfg.get("threshold", 0.5),
            silence_ms=ww_cfg.get("silence_ms", 700),
            device=mic_device,
        )
        if ww_cfg["enabled"]
        else None
    )

    greeting = str(cfg["tts"].get("greeting", "") or "").strip() or _auto_greeting()

    if listener:
        speaker.say(greeting)
        print(f"Listening for the wake word... (Ctrl+C to quit)")
        while True:
            try:
                audio = listener.listen()
            except KeyboardInterrupt:
                break
            print("[heard the wake word, listening to your question...]")
            t0 = time.time()
            try:
                user_text = transcriber.transcribe(audio, SAMPLE_RATE)
            except Exception:
                traceback.print_exc()
                continue
            print(f"[ears: {time.time() - t0:.1f}s]")
            if not user_text:
                print("[couldn't make out what you said]")
                continue
            if is_hallucination(user_text):
                continue
            try:
                reply_loop(client, transcriber, speaker, user_text)
            except KeyboardInterrupt:
                break
            except Exception:
                traceback.print_exc()
    else:
        speaker.say("Jarvis online. Voice input is off, using push-to-talk.")
        print("Push-to-talk mode: press Enter, speak, press Enter. (Ctrl+C to quit)")
        while True:
            try:
                input("[recording... press Enter to stop]\n")
            except (EOFError, KeyboardInterrupt):
                break
            import sounddevice as sd

            import numpy as np

            frames = []
            stream = sd.InputStream(device=mic_device, samplerate=SAMPLE_RATE, channels=1, dtype="float32")
            with stream:
                while stream.active:
                    data, _ = stream.read(SAMPLE_RATE // 10)
                    frames.append(data[:, 0])
                    if len(frames) > 30 and float(np.abs(np.concatenate(frames[-20:])).mean()) < 0.005:
                        break
            audio = np.concatenate(frames) if frames else np.zeros(0, dtype=np.float32)
            user_text = transcriber.transcribe(audio, SAMPLE_RATE)
            if not user_text:
                continue
            try:
                reply_loop(client, transcriber, speaker, user_text)
            except (KeyboardInterrupt, EOFError):
                break
            except Exception:
                traceback.print_exc()


if __name__ == "__main__":
    main()
