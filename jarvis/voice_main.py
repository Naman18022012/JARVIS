import logging
import time
import traceback

from .wakeword import find_device_by_name, wake_hit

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


def main() -> None:
    cfg = load_config()
    print("Loading voice models (first run downloads them)...")
    speaker = Speaker(cfg["tts"]["voice"], cfg["tts"].get("piper_voice", "en_US-amy-medium"))
    client: LLMClient = build_client(cfg, speaker=speaker)
    transcriber = Transcriber(cfg["stt"]["model"])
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
    followup = float(ww_cfg.get("followup_seconds", 20))
    listener = WakeWordListener(silence_ms=ww_cfg.get("silence_ms", 700), device=mic_device) if ww_cfg["enabled"] else None

    greeting = cfg["tts"].get("greeting", "Jarvis online.")

    if listener:
        speaker.say(greeting)
        print(f"Sleeping. Say '{wake_phrase}' to wake me. (Ctrl+C to quit)")
        awake_until = 0.0
        while True:
            try:
                audio = listener.listen()
            except KeyboardInterrupt:
                break
            t0 = time.time()
            try:
                user_text = transcriber.transcribe(audio, SAMPLE_RATE)
            except Exception:
                traceback.print_exc()
                continue
            print(f"[ears: {time.time() - t0:.1f}s]")
            if not user_text:
                dur = len(audio) / SAMPLE_RATE
                peak = float(abs(audio).max()) if len(audio) else 0.0
                if dur >= 9.5 and peak > 0.2:
                    print("[heard mostly loud background noise - pause the music to talk to me]")
                else:
                    print(f"[heard {dur:.1f}s of audio, peak {peak:.3f}, but couldn't transcribe - speak up or get closer]")
                continue
            if is_hallucination(user_text):
                continue
            now = time.time()
            awake = now < awake_until
            remainder = wake_hit(user_text, wake_phrase)
            if remainder is None and not awake:
                print(f"[ignored - say '{wake_phrase}' first: {user_text}]")
                continue
            if remainder == "":
                # Wake word alone: give a short window to speak the command
                # (20s in every-time mode, otherwise the normal followup time).
                awake_until = now + (followup if followup > 0 else 20.0)
                if not awake:
                    print("[awake... go ahead]")
                    speaker.say("Yes, sir?")
                continue
            command = remainder if remainder is not None else user_text
            awake_until = time.time() + followup
            try:
                reply_loop(client, transcriber, speaker, command)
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
