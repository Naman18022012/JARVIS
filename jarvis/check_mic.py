import numpy as np
import sounddevice as sd

from .stt import SAMPLE_RATE


def main() -> None:
    devices = [i for i in range(len(sd.query_devices())) if sd.query_devices(i)["max_input_channels"] > 0]
    default_in = sd.query_devices(kind="input")
    print(f"Default mic: {default_in['name']}")
    print("Other mics found:")
    for i in devices:
        marker = " <-- default" if i == default_in["index"] else ""
        print(f"  [{i}] {sd.query_devices(i)['name']}{marker}")
    print("\nSay something NOW (normal voice, 6 seconds)...\n")

    levels = []

    def callback(indata, frames, time_info, status):
        level = float(np.abs(indata).max())
        levels.append(level)
        bar = "#" * int(level * 60)
        print(f"\rlive level: {level:.3f} {bar:<60}", end="", flush=True)

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=int(SAMPLE_RATE * 0.128), callback=callback):
        sd.sleep(6000)

    peak = max(levels) if levels else 0.0
    print(f"\n\nPeak level: {peak:.3f}")
    if peak < 0.01:
        print("MIC IS SILENT. Fix: Settings > System > Sound > Input -> pick the right mic,")
        print("raise its volume to 100, make sure it is not muted, then run this again.")
    elif peak < 0.05:
        print("Mic barely audible. Raise the mic volume in Settings > System > Sound > Input.")
    else:
        print("Mic works. If the wake word still won't fire, run voice_main and tell me the score.")


if __name__ == "__main__":
    main()
