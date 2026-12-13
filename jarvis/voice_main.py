import logging

from .config import api_key, load_config
from .llm import LLMClient
from .main import build_client
from .stt import SAMPLE_RATE, Transcriber
from .tools import TOOLS_SPEC
from .tts import Speaker
from .wakeword import WakeWordListener

logging.basicConfig(
    filename="jarvis.log",
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)


def main() -> None:
    cfg = load_config()
    client: LLMClient = build_client(cfg)
    print("Loading voice models (first run downloads them)...")
    transcriber = Transcriber(cfg["stt"]["model"])
    speaker = Speaker(cfg["tts"]["voice"])
    ww_cfg = cfg["wake_word"]
    listener = WakeWordListener(threshold=ww_cfg["threshold"]) if ww_cfg["enabled"] else None

    greeting = cfg["tts"].get("greeting", "Jarvis online. Say hey Jarvis to talk to me.")

    if listener:
        speaker.say(greeting)
        print("Listening for the wake word... (Ctrl+C to quit)")
        loop = True
        while loop:
            try:
                audio = listener.listen()
                user_text = transcriber.transcribe(audio, SAMPLE_RATE)
            except KeyboardInterrupt:
                break
            if not user_text:
                continue
            print(f"you      > {user_text}")
            if user_text.lower() in {"exit", "goodbye", "stop"}:
                speaker.say("Goodbye.")
                break
            try:
                reply = client.chat(user_text, TOOLS_SPEC)
            except Exception as exc:
                reply = f"Problem: {exc}"
            print(f"jarvis   > {reply}\n")
            speaker.say(reply)
    else:
        speaker.say("Jarvis online. Voice input is off, using push-to-talk.")
        print("Push-to-talk mode: press Enter, speak, press Enter. (Ctrl+C to quit)")
        while True:
            try:
                input("[recording... press Enter to stop]\n")
            except (EOFError, KeyboardInterrupt):
                break
            import sounddevice as sd
            from .stt import SAMPLE_RATE

            import numpy as np

            frames = []
            stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32")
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
            print(f"you      > {user_text}")
            try:
                reply = client.chat(user_text, TOOLS_SPEC)
            except Exception as exc:
                reply = f"Problem: {exc}"
            print(f"jarvis   > {reply}\n")
            speaker.say(reply)


if __name__ == "__main__":
    main()
