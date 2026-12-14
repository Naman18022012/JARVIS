import logging
import time
import traceback

from .config import api_key, load_config
from .llm import LLMClient
from .main import build_client
from .stt import SAMPLE_RATE, Transcriber
from .tools import available_spec
from .tts import Speaker
from .wakeword import WakeWordListener

logging.basicConfig(
    filename="jarvis.log",
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
log = logging.getLogger("jarvis.voice_main")


def reply_loop(client: LLMClient, transcriber: Transcriber, speaker: Speaker, user_text: str, utterance_audio=None) -> None:
    print(f"you      > {user_text}")
    log.info("user: %s", user_text)
    if user_text.lower() in {"exit", "goodbye", "stop"}:
        speaker.say("Goodbye.")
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


def main() -> None:
    cfg = load_config()
    print("Loading voice models (first run downloads them)...")
    speaker = Speaker(cfg["tts"]["voice"], cfg["tts"].get("piper_voice", "en_US-amy-medium"))
    client: LLMClient = build_client(cfg, speaker=speaker)
    transcriber = Transcriber(cfg["stt"]["model"])
    ww_cfg = cfg["wake_word"]
    mic_device = cfg.get("mic", {}).get("device")
    listener = (
        WakeWordListener(threshold=ww_cfg["threshold"], silence_ms=ww_cfg.get("silence_ms", 700), device=mic_device)
        if ww_cfg["enabled"]
        else None
    )

    greeting = cfg["tts"].get("greeting", "Jarvis online. Say hey Jarvis to talk to me.")

    if listener:
        speaker.say(greeting)
        print("Listening for the wake word... (Ctrl+C to quit)")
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
            stream = sd.InputStream(device=cfg.get("mic", {}).get("device"), samplerate=SAMPLE_RATE, channels=1, dtype="float32")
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
