import sys
from pathlib import Path

import numpy as np
import sounddevice as sd

from .stt import SAMPLE_RATE


def _peak_on_device(index: int, seconds: float, live: bool) -> float | None:
    levels = []

    def callback(indata, frames, time_info, status):
        level = float(np.abs(indata).max())
        levels.append(level)
        if live:
            print(f"\rlive level: {level:.3f} {'#' * int(level * 60):<60}", end="", flush=True)

    try:
        with sd.InputStream(device=index, samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=int(SAMPLE_RATE * 0.128), callback=callback):
            sd.sleep(int(seconds * 1000))
    except Exception:
        return None
    return max(levels) if levels else 0.0


def _save_device(index: int) -> None:
    cfg_path = Path("config.yaml")
    text = cfg_path.read_text(encoding="utf-8") if cfg_path.exists() else ""
    lines = text.splitlines()
    out, replaced, in_mic = [], False, False
    for line in lines:
        if line.startswith("mic:"):
            in_mic = True
            out.append(line)
            continue
        if in_mic and line.strip().startswith("device:"):
            out.append(f"  device: {index}")
            replaced = True
            continue
        if in_mic and line and not line[0].isspace():
            if not replaced:
                out.append(f"  device: {index}")
                replaced = True
            in_mic = False
        out.append(line)
    if in_mic and not replaced:
        out.append(f"  device: {index}")
        replaced = True
    if not replaced:
        out.extend(["mic:", f"  device: {index}"])
    cfg_path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Saved. Jarvis will now always use mic [{index}].")


def main() -> None:
    args = sys.argv[1:]

    if args and args[0].isdigit():
        index = int(args[0])
        name = sd.query_devices(index)["name"]
        print(f"Testing mic [{index}]: {name}")
        print("Talk normally for 6 seconds...\n")
        peak = _peak_on_device(index, 6.0, live=True)
        print(f"\n\nPeak: {peak:.3f}")
        if peak and peak > 0.05:
            print("This mic HEARS you.")
            if len(args) > 1 and args[1].lower() == "save":
                _save_device(index)
            else:
                print(f"To make Jarvis use it forever, run:  python -m jarvis.check_mic {index} save")
        else:
            print("Still silent. Pick another number and test it.")
        return

    devices = [i for i in range(len(sd.query_devices())) if sd.query_devices(i)["max_input_channels"] > 0]
    print(f"Scanning {len(devices)} mics. KEEP TALKING the whole time - say 'hey jarvis' over and over...\n")
    results = []
    for i in devices:
        name = sd.query_devices(i)["name"]
        peak = _peak_on_device(i, 2.5, live=False)
        verdict = "DEAD" if peak is None else f"peak {peak:.3f}" + ("  <-- HEARS YOU" if peak > 0.05 else "")
        results.append((i, name, peak))
        print(f"  [{i}] {name}: {verdict}")

    heard = [(i, n, p) for i, n, p in results if p and p > 0.05]
    if heard:
        best = max(heard, key=lambda r: r[2])
        print(f"\nBest mic: [{best[0]}] {best[1]}")
        print(f"Test it properly:  python -m jarvis.check_mic {best[0]}")
        print(f"Then lock it in:   python -m jarvis.check_mic {best[0]} save")
    else:
        print("\nNo mic heard anything. Check the physical mute key and Settings > System > Sound > Input.")


if __name__ == "__main__":
    main()
