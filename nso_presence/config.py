"""Kalıcı ayarlar: %APPDATA%\\NSO-Discord-Presence\\config.json"""
from __future__ import annotations

import copy
import json
import logging
import os
import shutil
import threading
from pathlib import Path

log = logging.getLogger(__name__)

_APPDATA = Path(os.environ.get("APPDATA") or Path.home())
CONFIG_DIR = _APPDATA / "NSO-Discord-Presence"
CONFIG_PATH = CONFIG_DIR / "config.json"
_LEGACY_DIR = _APPDATA / "NSO-Discord-RPC"

# Önceki sürümün ayar klasörünü bir kereliğine taşı
if not CONFIG_DIR.exists() and _LEGACY_DIR.exists():
    try:
        shutil.move(str(_LEGACY_DIR), str(CONFIG_DIR))
    except OSError:
        CONFIG_DIR = _LEGACY_DIR
        CONFIG_PATH = CONFIG_DIR / "config.json"

DEFAULTS = {
    "discord_client_id": "",          # Discord Developer Portal -> Application ID
    "mode": "local",                  # "coral" | "local"
    "poll_interval": 60,              # saniye (Coral). 60'ın altına inmeyin.
    "f_provider": "nxapi",            # providers.PROVIDERS anahtarı
    "f_api_url": "",                  # boş = providers.F_API_URLS varsayılanı
    "f_api_auth_token": "",           # elle girilen sabit token (genelde gerekmez)
    "nxapi_auth_client_id": "",       # nxapi-auth.fancy.org.uk/oauth/clients -> Client ID
    "nxapi_auth_client_secret": "",   # yalnızca 'confidential' istemci ise
    "nso_app_version": "",            # boş = sağlayıcıdan / DEFAULT_NSO_VERSION
    "coral_encryption": "auto",       # "auto" | true | false
    "coral_endpoints": {},            # örn. {"login": "/v4/Account/Login", "friends": "/v4/Friend/List"}
    "session_token": "",              # Nintendo session_token (YAN hesap!)
    "coral_session": {},              # otomatik: geçerli Coral oturumu (yeniden girişi önler)
    "tracked_nsa_id": "",
    "tracked_name": "",
    "status_text": "Nintendo Switch", # Discord'da oyun adının altındaki satır
    "default_image": "",              # görseli olmayan oyunlar için URL veya Discord asset anahtarı
    "local_games": [
        {"name": "Mario Kart 8 Deluxe", "image": ""},
        {"name": "The Legend of Zelda: Tears of the Kingdom", "image": ""},
        {"name": "Super Smash Bros. Ultimate", "image": ""},
        {"name": "Animal Crossing: New Horizons", "image": ""},
    ],
    "current_local_game": None,       # local_games içindeki indeks
}


class Config:
    def __init__(self, path: Path = CONFIG_PATH):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        with self._lock:
            self.data = copy.deepcopy(DEFAULTS)
            if self.path.exists():
                try:
                    self.data.update(json.loads(self.path.read_text("utf-8")))
                except (OSError, ValueError) as e:
                    log.error("config.json okunamadı (%s), varsayılanlar kullanılıyor", e)
            else:
                self.save()

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), "utf-8")
            os.replace(tmp, self.path)

    def get(self, key):
        with self._lock:
            return copy.deepcopy(self.data.get(key, DEFAULTS.get(key)))

    def set(self, key, value, save: bool = True) -> None:
        with self._lock:
            self.data[key] = value
            if save:
                self.save()
