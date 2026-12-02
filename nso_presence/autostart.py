"""Windows oturum açılışında otomatik başlatma (HKCU\\...\\Run). Yönetici izni gerekmez."""
from __future__ import annotations

import os
import sys
import winreg

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "NSO-Discord-Presence"
LEGACY_VALUE_NAMES = ("NSO-Discord-RPC",)
LAUNCHER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "launcher.pyw")


def command() -> str:
    if getattr(sys, "frozen", False):  # PyInstaller ile derlenmiş .exe
        return f'"{sys.executable}"'
    exe = sys.executable
    pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return f'"{pythonw if os.path.exists(pythonw) else exe}" "{LAUNCHER}"'


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            value, _ = winreg.QueryValueEx(k, VALUE_NAME)
            return bool(value)
    except OSError:
        return False


def _delete(k, name: str) -> None:
    try:
        winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


def enable() -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        for name in LEGACY_VALUE_NAMES:
            _delete(k, name)
        winreg.SetValueEx(k, VALUE_NAME, 0, winreg.REG_SZ, command())


def disable() -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        for name in (VALUE_NAME, *LEGACY_VALUE_NAMES):
            _delete(k, name)


def refresh() -> None:
    """Etkinse komutu güncel konuma göre yeniler (uygulama taşındıysa)."""
    if is_enabled():
        enable()
