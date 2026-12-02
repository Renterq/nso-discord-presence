"""
f-token sağlayıcıları.

Endpoint değişirse TEK SATIR değiştirmeniz yeterli:
    F_API_URLS["nxapi"]  veya  F_API_URLS["imink"]
ya da config.json içindeki "f_api_url" alanını doldurun (kod değişmeden geçersiz kılar).

Yeni bir servis eklemek için FProvider'dan türetip PROVIDERS sözlüğüne kaydedin.
"""
from __future__ import annotations

import base64
import json
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

import requests

from . import REPO_URL, __version__

# ---- Tek satırdan güncellenecek yerler -------------------------------------
F_API_URLS = {
    "nxapi": "https://nxapi-znca-api.fancy.org.uk/api/znca",
    "imink": "https://api.imink.app",
}
DEFAULT_NSO_VERSION = "3.6.0"   # sağlayıcı /config döndürmezse kullanılır
CLIENT_NAME = f"nso-discord-presence/{__version__} (+{REPO_URL})"  # nxapi kuralı: ad, sürüm, iletişim
NXAPI_AUTH_TOKEN_URL = "https://nxapi-auth.fancy.org.uk/api/oauth/token"
NXAPI_AUTH_SCOPE = "ca:gf ca:er ca:dr"
# nxapi src/api/coral.ts -> ZNCA_API_COMPATIBILITY_VERSION ("Invalid X-znca-Client-Version" hatasında güncelleyin)
ZNCA_API_COMPATIBILITY_VERSION = "d8fAZDPzwimzQ7c6"
# ---------------------------------------------------------------------------


def b64decode_any(s: str) -> bytes:
    """Standart veya URL-safe, dolgulu veya dolgusuz base64 çözer."""
    s = s.strip().replace("-", "+").replace("_", "/")
    return base64.b64decode(s + "=" * (-len(s) % 4))


class FTokenError(Exception):
    """f-token üretimi / şifreleme başarısız."""


class RateLimitError(FTokenError):
    """Sağlayıcı geçici olarak istek sınırına ulaştı (HTTP 429)."""


class NxapiAuth:
    """nxapi-auth OAuth istemci kimlik doğrulaması (client_credentials).

    Token kısa ömürlüdür ve yalnızca bellekte tutulur (diske yazılmaz).
    """

    def __init__(self, client_id: str, client_secret: str = "", timeout: int = 20):
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout = timeout
        self._token: Optional[str] = None
        self._refresh: Optional[str] = None
        self._expiry = 0.0

    def invalidate(self) -> None:
        self._token = None
        self._expiry = 0.0

    def _request(self, data: dict) -> requests.Response:
        data = {**data, "client_id": self.client_id}
        if self.client_secret:
            data["client_secret"] = self.client_secret
        try:
            return requests.post(NXAPI_AUTH_TOKEN_URL, data=data, timeout=self.timeout,
                                 headers={"Accept": "application/json", "User-Agent": CLIENT_NAME})
        except requests.RequestException as e:
            raise FTokenError(f"nxapi-auth: bağlantı hatası: {e}") from e
        if r.status_code == 429:
            raise RateLimitError("nxapi-auth: çok fazla istek (HTTP 429)")

    def token(self) -> str:
        if self._token and time.time() < self._expiry:
            return self._token
        r = None
        if self._refresh:
            r = self._request({"grant_type": "refresh_token", "refresh_token": self._refresh})
            if r.status_code != 200:  # invalid_grant -> yeniden client_credentials
                self._refresh, r = None, None
        if r is None:
            r = self._request({"grant_type": "client_credentials", "scope": NXAPI_AUTH_SCOPE})
        try:
            d = r.json()
        except ValueError:
            d = {}
        if d.get("error") == "invalid_scope":
            raise FTokenError("nxapi-auth: istemcinizde izin yok. nxapi-auth.fancy.org.uk/oauth/clients → "
                              "istemciniz → 'Scope' bölümünde ca:gf, ca:er, ca:dr işaretleyip Save; "
                              "'Allowed grant types' bölümünde 'Client credentials' ve 'Refresh token' açın.")
        if r.status_code != 200 or "access_token" not in d:
            raise FTokenError(f"nxapi-auth token alınamadı (HTTP {r.status_code}): "
                              f"{d.get('error_description') or d.get('error') or r.text[:200]} "
                              "- Client ID doğru mu, scope 'ca:gf ca:er ca:dr' seçili mi?")
        self._token = d["access_token"]
        self._refresh = d.get("refresh_token") or self._refresh
        self._expiry = time.time() + int(d.get("expires_in", 300)) - 30
        return self._token


@dataclass
class FResult:
    f: str
    request_id: str
    timestamp: int
    encrypted_token_request: Optional[str] = None  # base64, yalnızca şifreli akışta


class FProvider(ABC):
    name = "base"
    supports_encryption = False

    def __init__(self, base_url: Optional[str] = None, auth_token: str = "",
                 auth: Optional[NxapiAuth] = None, timeout: int = 20):
        self.base_url = (base_url or F_API_URLS[self.name]).rstrip("/")
        self.auth_token = auth_token   # sabit token (elle girilmiş)
        self.auth = auth               # otomatik token (nxapi-auth Client ID)
        self.timeout = timeout
        self.session = requests.Session()

    def _headers(self, app_version: str, accept: str = "application/json") -> dict:
        h = {
            "Content-Type": "application/json",
            "Accept": accept,
            "User-Agent": CLIENT_NAME,
            "X-znca-Client-Version": ZNCA_API_COMPATIBILITY_VERSION,
            "X-znca-Platform": "Android",
            "X-znca-Version": app_version,
        }
        token = self.auth.token() if self.auth else self.auth_token
        if token:
            h["Authorization"] = f"Bearer {token}"
        return h

    def _post(self, path: str, body: dict, app_version: str, accept: str = "application/json") -> requests.Response:
        url = self.base_url + path
        try:
            r = self.session.post(url, json=body, headers=self._headers(app_version, accept), timeout=self.timeout)
            if r.status_code == 401 and self.auth:  # token süresi dolmuş olabilir: bir kez yenile
                self.auth.invalidate()
                r = self.session.post(url, json=body, headers=self._headers(app_version, accept),
                                      timeout=self.timeout)
        except requests.RequestException as e:
            raise FTokenError(f"{self.name}: bağlantı hatası: {e}") from e
        if r.status_code == 401 and not (self.auth or self.auth_token):
            raise FTokenError(f"{self.name}: istemci yetkisi gerekiyor. Ayarlar → "
                              "'nxapi-auth Client ID…' ile istemci kimliğinizi girin.")
        if r.status_code == 429:
            raise RateLimitError(f"{self.name}: çok fazla istek (HTTP 429)")
        if r.status_code != 200:
            raise FTokenError(f"{self.name}: HTTP {r.status_code}: {r.text[:300]}")
        return r

    def latest_version(self) -> Optional[str]:
        """Sağlayıcının desteklediği en güncel NSO sürümü (biliniyorsa)."""
        return None

    @abstractmethod
    def generate(self, token: str, hash_method: int, na_id: str, app_version: str,
                 coral_user_id: Optional[str] = None,
                 encrypt_token_request: Optional[dict] = None) -> FResult:
        ...

    # Coral 3.x istek/yanıt şifrelemesi (destekleyen sağlayıcılar için). data = JSON metni
    def encrypt_request(self, url: str, token: Optional[str], data: str, app_version: str) -> bytes:
        raise FTokenError(f"{self.name} istek şifrelemeyi desteklemiyor")

    def decrypt_response(self, data: bytes, app_version: str) -> dict:
        raise FTokenError(f"{self.name} yanıt çözmeyi desteklemiyor")


class NxapiZncaProvider(FProvider):
    """nxapi-znca-api (samuelthomas2774). Kendi sunucunuzu da gösterebilirsiniz.

    İstek biçimleri nxapi'nin src/api/f.ts (ZncaApiNxapi) dosyasıyla birebir aynıdır.
    """
    name = "nxapi"
    supports_encryption = True

    def latest_version(self) -> Optional[str]:
        try:
            r = self.session.get(self.base_url + "/config", headers={"User-Agent": CLIENT_NAME}, timeout=self.timeout)
            if r.ok:
                return r.json().get("nso_version")
        except (requests.RequestException, ValueError):
            pass
        return None

    def generate(self, token, hash_method, na_id, app_version, coral_user_id=None, encrypt_token_request=None):
        body = {"hash_method": str(hash_method), "token": token, "na_id": na_id}
        if coral_user_id:
            body["coral_user_id"] = coral_user_id
        if encrypt_token_request:
            body["encrypt_token_request"] = encrypt_token_request
        try:
            d = self._post("/f", body, app_version).json()
        except ValueError as e:
            raise FTokenError("nxapi: geçersiz JSON yanıtı") from e
        if "f" not in d:
            raise FTokenError(f"nxapi: yanıtta f yok: {str(d)[:300]}")
        return FResult(d["f"], d.get("request_id", ""), int(d.get("timestamp", 0)),
                       d.get("encrypted_token_request"))

    def encrypt_request(self, url, token, data, app_version):
        r = self._post("/encrypt-request", {"url": url, "token": token, "data": data}, app_version)
        try:
            d = r.json()
            return b64decode_any(d["data"])
        except (ValueError, KeyError) as e:
            raise FTokenError(f"nxapi: encrypt-request yanıtı beklenmedik: {r.text[:200]}") from e

    def decrypt_response(self, data, app_version):
        r = self._post("/decrypt-response", {"data": base64.b64encode(data).decode()}, app_version,
                       accept="text/plain")
        try:
            return json.loads(r.text)
        except ValueError as e:
            raise FTokenError("nxapi: çözülen yanıt JSON değil") from e


class IminkProvider(FProvider):
    """imink f API. Şifrelemeyi desteklemez -> güncel Coral (3.x) sürümlerinde yetersiz kalır."""
    name = "imink"
    supports_encryption = False

    def generate(self, token, hash_method, na_id, app_version, coral_user_id=None, encrypt_token_request=None):
        if encrypt_token_request:
            raise FTokenError("imink şifreli login gövdesi üretemiyor")
        body = {"token": token, "hash_method": hash_method, "na_id": na_id, "request_id": str(uuid.uuid4())}
        if coral_user_id:
            body["coral_user_id"] = coral_user_id
        try:
            d = self._post("/f", body, app_version).json()
        except ValueError as e:
            raise FTokenError("imink: geçersiz JSON yanıtı") from e
        if "f" not in d:
            raise FTokenError(f"imink: yanıtta f yok: {str(d)[:300]}")
        return FResult(d["f"], d.get("request_id", body["request_id"]), int(d.get("timestamp", 0)))


PROVIDERS: dict[str, type[FProvider]] = {
    NxapiZncaProvider.name: NxapiZncaProvider,
    IminkProvider.name: IminkProvider,
}


def make_provider(name: str, base_url: str = "", auth_token: str = "",
                  client_id: str = "", client_secret: str = "") -> FProvider:
    try:
        cls = PROVIDERS[name]
    except KeyError:
        raise FTokenError(f"Bilinmeyen f sağlayıcısı: {name} (seçenekler: {', '.join(PROVIDERS)})")
    auth = NxapiAuth(client_id, client_secret) if (client_id and name == "nxapi") else None
    return cls(base_url or None, auth_token, auth)
