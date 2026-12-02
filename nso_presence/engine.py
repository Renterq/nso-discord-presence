"""Arka plan motoru: Coral sorgulama + Discord RPC. Arayüz yalnızca send() ile komut yollar."""
from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Callable, Optional

from .config import Config
from .discord_presence import DiscordPresence, RpcError
from .providers import FTokenError, RateLimitError, make_provider
from .coral import CoralError, Friend, NintendoAuthError, NsoClient

log = logging.getLogger(__name__)

ERROR_BACKOFF = 300       # Coral hatasında tekrar denemeden önce bekleme (sn)
RATE_LIMIT_BACKOFF = 1800  # f servisi istek sınırına ulaştığında bekleme (sn)


class Engine(threading.Thread):
    def __init__(self, cfg: Config, on_change: Callable[[], None] = lambda: None,
                 notify: Callable[[str, str], None] = lambda t, m: None):
        super().__init__(daemon=True, name="engine")
        self.cfg = cfg
        self.on_change = on_change
        self.notify = notify
        self.q: queue.Queue = queue.Queue()
        self.rpc = DiscordPresence()
        self.client: Optional[NsoClient] = None
        self.friends: list[Friend] = []
        self.status = "Başlatılıyor…"
        self.paused = False
        self._next_poll = 0.0
        self._cur_key: Optional[tuple] = None
        self._cur_start: Optional[float] = None
        self._last_error: Optional[str] = None

    # ------------------------------------------------------------ public ---
    def send(self, cmd: str, *args) -> None:
        self.q.put((cmd, args))

    # ------------------------------------------------------------ loop -----
    def run(self) -> None:
        self.send("tick")
        while True:
            if self.cfg.get("mode") == "coral":
                timeout = max(0.5, self._next_poll - time.time())
            else:
                timeout = 30.0  # yerel modda presence'ı düzenli yeniden gönder (Discord yeniden başlarsa)
            try:
                cmd, args = self.q.get(timeout=timeout)
            except queue.Empty:
                cmd, args = "tick", ()
            if cmd == "stop":
                self.rpc.clear()
                self.rpc.close()
                return
            try:
                self._handle(cmd, args)
            except Exception as e:  # motor asla ölmesin
                log.exception("Komut hatası: %s", cmd)
                self._set_status(f"Hata: {e}")

    def _handle(self, cmd: str, args: tuple) -> None:
        if cmd in ("mode", "track", "local_game", "resume"):
            self.paused = False
        if cmd == "mode":
            self.cfg.set("mode", args[0])
            self._cur_key = None
            self._next_poll = 0
        elif cmd == "track":
            self.cfg.set("tracked_nsa_id", args[0], save=False)
            self.cfg.set("tracked_name", args[1])
            self._cur_key = None
            self._next_poll = 0
        elif cmd == "local_game":
            self.cfg.set("current_local_game", args[0], save=False)
            self.cfg.set("mode", "local")
            self._cur_key = None
        elif cmd == "pause":
            self.paused = True
            self.rpc.clear()
            self._set_status("Paylaşım duraklatıldı")
            return
        elif cmd == "reset_client":  # giriş / sağlayıcı değişti
            self.client = None
            self._last_error = None
            self._next_poll = 0
        elif cmd == "refresh":
            self._next_poll = 0

        if self.paused:
            return
        if self.cfg.get("mode") == "coral":
            if time.time() >= self._next_poll:
                self._poll_coral()
        else:
            self._push_local()

    # ------------------------------------------------------------ helpers --
    def _set_status(self, text: str) -> None:
        if text != self.status:
            log.info("Durum: %s", text)
        self.status = text
        self.on_change()

    def _start_for(self, key: tuple, hint: float = 0) -> float:
        if key != self._cur_key:
            self._cur_key = key
            now = time.time()
            self._cur_start = hint if 0 < now - hint < 6 * 3600 else now
        return self._cur_start

    def _rpc(self, **kw) -> bool:
        try:
            self.rpc.update(self.cfg.get("discord_client_id"), **kw)
            return True
        except RpcError as e:
            self._set_status(str(e))
            return False

    # ------------------------------------------------------------ local ----
    def _push_local(self) -> None:
        games = self.cfg.get("local_games") or []
        idx = self.cfg.get("current_local_game")
        if idx is None or not (0 <= idx < len(games)):
            self.rpc.clear()
            self._set_status("Hızlı Oyun Seçici: bir oyun seçin")
            return
        g = games[idx]
        start = self._start_for(("local", g["name"]))
        if self._rpc(title=g["name"], state=g.get("state") or self.cfg.get("status_text"),
                     image=g.get("image") or self.cfg.get("default_image"), start=start):
            self._set_status(f"Oynanıyor: {g['name']}")

    # ------------------------------------------------------------ coral ----
    def _make_client(self) -> NsoClient:
        enc = self.cfg.get("coral_encryption")
        provider = make_provider(self.cfg.get("f_provider"), self.cfg.get("f_api_url"),
                                 self.cfg.get("f_api_auth_token"),
                                 self.cfg.get("nxapi_auth_client_id"),
                                 self.cfg.get("nxapi_auth_client_secret"))
        client = NsoClient(self.cfg.get("session_token"), provider,
                           app_version=self.cfg.get("nso_app_version"),
                           use_encryption=None if enc == "auto" else bool(enc),
                           endpoints=self.cfg.get("coral_endpoints"))
        if client.import_session(self.cfg.get("coral_session")):
            log.info("Kayıtlı Coral oturumu kullanılıyor")
        return client

    def _save_session(self) -> None:
        data = self.client.export_session() if self.client else {}
        if data != (self.cfg.get("coral_session") or {}):
            self.cfg.set("coral_session", data)

    def _poll_coral(self) -> None:
        interval = max(30, int(self.cfg.get("poll_interval") or 60))
        self._next_poll = time.time() + interval
        try:
            if self.client is None:
                self.client = self._make_client()
            friends = self.client.friends()
            self._save_session()
        except RateLimitError as e:
            # Sağlayıcı geçici olarak sınırladı: sık denemek sınırı uzatır, uzun bekle
            self._next_poll = time.time() + RATE_LIMIT_BACKOFF
            when = time.strftime("%H:%M", time.localtime(self._next_poll))
            self._set_status(f"Giriş servisi yoğun, {when}'de tekrar denenecek")
            log.warning("%s", e)
            if self._last_error != "rate_limit":
                self._last_error = "rate_limit"
                self.notify("Giriş servisi geçici olarak sınırladı",
                            f"{when}'de otomatik olarak tekrar denenecek.")
            return
        except (FTokenError, NintendoAuthError, CoralError, OSError) as e:
            msg = str(e)
            # Ağ hatası (ör. açılışta internet henüz yok): bildirim yok, kısa aralıkla tekrar dene
            if isinstance(e, OSError) or getattr(e, "status", None) == "network" or "bağlantı hatası" in msg:
                self._next_poll = time.time() + interval
                self._set_status("İnternet bekleniyor…")
                return
            self._next_poll = time.time() + max(interval, ERROR_BACKOFF)
            self.client = None  # bir sonraki denemede temiz oturumla başla
            self.cfg.set("coral_session", {})
            self.rpc.clear()
            self._set_status(f"Nintendo bağlantı hatası: {msg}")
            if msg != self._last_error:
                self._last_error = msg
                self.notify("Nintendo bağlantısı kurulamadı",
                            f"{msg[:150]}\nManuel moda geçmek için: Mod → Manuel")
            return

        self._last_error = None
        self.friends = sorted(friends, key=lambda f: f.name.lower())
        tracked = self.cfg.get("tracked_nsa_id")
        f = next((x for x in friends if x.nsa_id == tracked), None)
        if not tracked:
            self.rpc.clear()
            self._set_status("Takip edilecek hesabı seçin")
        elif f is None:
            self.rpc.clear()
            self._set_status(f"'{self.cfg.get('tracked_name')}' arkadaş listesinde yok")
        elif f.is_playing:
            start = self._start_for(("coral", f.game_name), f.updated_at)
            button = {"label": "Nintendo eShop", "url": f.shop_uri} if f.shop_uri.startswith("http") else None
            if self._rpc(title=f.game_name, state=self.cfg.get("status_text"),
                         image=f.game_image or self.cfg.get("default_image"),
                         start=start, button=button):
                self._set_status(f"{f.name}: {f.game_name}")
        else:
            self._cur_key = None
            self.rpc.clear()
            self._set_status(f"{f.name}: {f.state.lower()}")
        self.on_change()
