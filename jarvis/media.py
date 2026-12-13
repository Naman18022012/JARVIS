import logging

log = logging.getLogger("jarvis.media")


def _pyautogui():
    import pyautogui

    pyautogui.FAILSAFE = False
    return pyautogui


def play_pause() -> str:
    _pyautogui().press("playpause")
    return "Toggled play/pause"


def next_track() -> str:
    _pyautogui().press("nexttrack")
    return "Skipped to next track"


def prev_track() -> str:
    _pyautogui().press("prevtrack")
    return "Went to previous track"


def volume_set(percent: int) -> str:
    percent = max(0, min(100, int(percent)))
    try:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        volume = cast(interface, POINTER(IAudioEndpointVolume))
        volume.SetMasterVolumeLevelScalar(percent / 100.0, None)
        return f"Volume set to {percent}%"
    except Exception as exc:
        log.warning("pycaw volume failed, falling back to key presses: %s", exc)
        gui = _pyautogui()
        for _ in range(50):
            gui.press("volumedown")
        for _ in range(percent // 2):
            gui.press("volumeup")
        return f"Volume set to roughly {percent}%"
