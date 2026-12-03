"""Kalıcı ayarlar: %APPDATA%\\NSO-Discord-Presence\\config.json"""
from __future__ import annotations

import copy
import json
import logging
import os
import shutil
import threading
import time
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

    @property
    def backup_path(self) -> Path:
        return self.path.with_name(self.path.stem + ".bak.json")

    @staticmethod
    def _read(path: Path) -> dict | None:
        """Geçerli bir ayar dosyasıysa içeriğini, değilse None döndürür."""
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _write_atomic(path: Path, text: str) -> None:
        """Ani kapanmaya dayanıklı yazım: geçici dosya -> diske zorla yaz -> tek adımda değiştir."""
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def load(self) -> None:
        with self._lock:
            self.data = copy.deepcopy(DEFAULTS)
            if not self.path.exists() and not self.backup_path.exists():
                self.save()
                return
            data = self._read(self.path)
            if data is None:
                data = self._read(self.backup_path)
                if self.path.exists():  # bozuk dosyayı silme, incelenebilsin diye kenara al
                    corrupt = self.path.with_name(f"config.corrupt-{time.strftime('%Y%m%d-%H%M%S')}.json")
                    try:
                        os.replace(self.path, corrupt)
                    except OSError:
                        pass
                if data is None:
                    log.error("Ayar dosyası ve yedeği okunamadı, varsayılanlar kullanılıyor")
                    return
                log.warning("Ayar dosyası bozuk bulundu, yedekten geri yüklendi")
                self.data.update(data)
                self.save()
                return
            self.data.update(data)
            if self._read(self.backup_path) is None:  # eski sürümden gelenler için ilk yedek
                try:
                    self._write_atomic(self.backup_path, json.dumps(data, indent=2, ensure_ascii=False))
                except OSError as e:
                    log.warning("Ayar yedeği yazılamadı: %s", e)

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            text = json.dumps(self.data, indent=2, ensure_ascii=False)
            # Önce ana dosya, sonra yedek: herhangi bir anda en az biri sağlamdır
            self._write_atomic(self.path, text)
            self._write_atomic(self.backup_path, text)

    def get(self, key):
        with self._lock:
            return copy.deepcopy(self.data.get(key, DEFAULTS.get(key)))

    def set(self, key, value, save: bool = True) -> None:
        with self._lock:
            self.data[key] = value
            if save:
                self.save()
