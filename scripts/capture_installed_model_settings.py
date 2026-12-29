from __future__ import annotations

import ctypes
import os
import subprocess
import time
from pathlib import Path

from PIL import ImageGrab

from acceptance_windows_installer_provider_v2 import find_window


def main() -> int:
    shortcut = Path(r"C:\Users\Public\Desktop\梦幻账号成长投资助手.lnk")
    output = Path(__file__).resolve().parents[1] / "artifacts" / "windows_installer_provider_v2" / "model_settings.png"
    os.startfile(str(shortcut))
    hwnd, rect = find_window("梦幻账号成长投资助手", timeout=25)
    time.sleep(9)
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)
    time.sleep(1)
    # Stable installed 1280x900 layout: Settings is the final navigation row.
    client_x, client_y = 96, 505
    packed = (client_y << 16) | client_x
    user32.SendMessageW(hwnd, 0x0201, 0x0001, packed)
    user32.SendMessageW(hwnd, 0x0202, 0x0000, packed)
    time.sleep(3)
    left, top, right, bottom = rect
    output.parent.mkdir(parents=True, exist_ok=True)
    ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True).save(output)
    subprocess.run(["taskkill", "/IM", "梦幻账号成长投资助手.exe", "/T", "/F"], capture_output=True)
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
