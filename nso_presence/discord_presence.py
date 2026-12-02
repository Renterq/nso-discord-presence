"""pypresence sarmalayıcı: tembel bağlanma, otomatik yeniden bağlanma, tekrar eden güncellemeleri atlama.

Tüm çağrılar TEK bir iş parçacığından (Engine) yapılmalı.
"""
from __future__ import annotations

import logging
from typing import Optional

from pypresence import Presence

log = logging.getLogger(__name__)


class RpcError(Exception):
    pass


class DiscordPresence:
    def __init__(self):
        self.client_id: Optional[str] = None
        self.rpc: Optional[Presence] = None
        self.connected = False
        self._last: Optional[dict] = None

    def _ensure(self, client_id: str) -> None:
        if not client_id:
            raise RpcError("Discord Application ID ayarlı değil (Ayarlar menüsü).")
        if self.connected and self.rpc and client_id == self.client_id:
            return
        self.close()
        # pypresence her connect()'te taze bir asyncio döngüsü kurar, close()'da kapatır.
        self.rpc = Presence(client_id)
        self.rpc.connect()
        self.client_id = client_id
        self.connected = True
        self._last = None
        log.info("Discord RPC bağlandı")

    def update(self, client_id: str, *, title: str, state: str = "", image: str = "",
               image_text: str = "", start: Optional[float] = None,
               button: Optional[dict] = None) -> None:
        title = (title or "Nintendo Switch").ljust(2)[:128]
        payload = {
            "details": title,
            "state": state[:128] or None,
            "large_image": image or None,
            "large_text": (image_text or title)[:128],
            "start": int(start) if start else None,
            "buttons": [button] if button else None,
        }
        payload = {k: v for k, v in payload.items() if v}
        if self.connected and payload == self._last:
            return
        try:
            self._ensure(client_id)
            self.rpc.update(**payload)
            self._last = payload
        except RpcError:
            raise
        except Exception as e:  # DiscordNotFound, InvalidPipe, PipeClosed, OSError...
            self.connected = False
            raise RpcError(f"Discord'a bağlanılamadı ({type(e).__name__}): Discord açık mı?") from e

    def clear(self) -> None:
        if self.connected and self.rpc and self._last is not None:
            try:
                self.rpc.clear()
            except Exception:
                self.connected = False
        self._last = None

    def close(self) -> None:
        if self.rpc:
            try:
                self.rpc.close()
            except Exception:
                pass
        self.rpc = None
        self.connected = False
