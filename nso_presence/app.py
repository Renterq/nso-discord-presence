"""
Giriş noktası.

  pythonw launcher.pyw            Sistem tepsisinde çalıştır
  python -m nso_presence --check  Coral bağlantısını terminalde sına, arkadaş listesini yazdır
  python -m nso_presence --version
"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
from logging.handlers import RotatingFileHandler

from . import APP_NAME, __version__
from .config import CONFIG_DIR, Config

log = logging.getLogger("app")
_mutex = None


def setup_logging(console: bool) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(CONFIG_DIR / "app.log", maxBytes=512_000, backupCount=2, encoding="utf-8")]
    if console and sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    def excepthook(exc_type, exc, tb):
        log.critical("Beklenmeyen hata", exc_info=(exc_type, exc, tb))
    sys.excepthook = excepthook
    threading.excepthook = lambda a: excepthook(a.exc_type, a.exc_value, a.exc_traceback)


def acquire_single_instance() -> bool:
    """Aynı anda yalnızca bir kopya çalışır (Windows adlandırılmış mutex)."""
    global _mutex
    import ctypes
    kernel32 = ctypes.windll.kernel32
    _mutex = kernel32.CreateMutexW(None, False, "Local\\NSO-Discord-Presence")
    return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def check_coral() -> int:
    from .coral import build_login_url, exchange_session_token, parse_redirect
    from .engine import Engine

    cfg = Config()
    if not cfg.get("session_token"):
        url, verifier, state = build_login_url()
        print("Bu adresi tarayıcıda açın, giriş yapın ve 'Bu kişiyi seç' bağlantısını kopyalayın:\n")
        print(url, "\n")
        link = input("Bağlantı: ")
        cfg.set("session_token", exchange_session_token(parse_redirect(link, state), verifier))
        print("Giriş kaydedildi.")

    client = Engine(cfg)._make_client()
    print(f"Sağlayıcı: {client.provider.name}  NSO sürümü: {client.app_version}  "
          f"şifreleme: {'açık' if client.use_encryption else 'kapalı'}")
    friends = client.friends()
    print(f"\n{len(friends)} arkadaş:")
    for f in friends:
        game = f" — {f.game_name}" if f.is_playing else ""
        print(f"  {f.name:<20} {f.state:<9}{game}")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # Türkçe konsolda özel karakterler çökertmesin
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    ap = argparse.ArgumentParser(prog="nso_presence", description=APP_NAME)
    ap.add_argument("--check", action="store_true", help="Coral bağlantısını sına ve arkadaş listesini yazdır")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args = ap.parse_args()

    setup_logging(console=args.check)
    if args.check:
        try:
            return check_coral()
        except Exception as e:
            log.error("Bağlantı sınaması başarısız: %s", e)
            return 1

    if not acquire_single_instance():
        log.info("Uygulama zaten çalışıyor")
        return 0
    log.info("%s %s başlatılıyor", APP_NAME, __version__)
    from .tray import TrayApp
    TrayApp().run()
    return 0
