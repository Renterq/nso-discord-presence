"""
Nintendo Account OAuth + Coral (Nintendo Switch Online) API istemcisi.

Akış:
  1) build_login_url()  -> tarayıcıda giriş, "Bu kişiyi seç" bağlantısı kopyalanır
  2) exchange_session_token(link) -> uzun ömürlü session_token (config'e kaydedilir)
  3) NsoClient.login(): session_token -> id_token -> f (hash_method=1)
                        -> Account/Login -> webApiServerCredential.accessToken
  4) NsoClient.friends(): Friend/List (Bearer coral token)
"""
from __future__ import annotations

import base64
import hashlib
import logging
import secrets
import time
import urllib.parse
from dataclasses import dataclass
from typing import Optional

import requests

import json

from .providers import FProvider, FTokenError, DEFAULT_NSO_VERSION, b64decode_any

log = logging.getLogger(__name__)

NA_CLIENT_ID = "71b963c1b7b6d119"
REDIRECT_URI = f"npf{NA_CLIENT_ID}://auth"
ACCOUNTS_BASE = "https://accounts.nintendo.com/connect/1.0.0"
NA_API_BASE = "https://api.accounts.nintendo.com/2.0.0"
CORAL_BASE = "https://api-lp1.znc.srv.nintendo.net"
SCOPES = "openid user user.birthday user.mii user.screenName"

# Nintendo yol değiştirirse config.json -> "coral_endpoints" ile geçersiz kılınır.
DEFAULT_ENDPOINTS = {"login": "/v4/Account/Login", "renew": "/v4/Account/GetToken",
                     "friends": "/v4/Friend/List"}
ANDROID_VERSION = "12"

STATUS_OK = 0
STATUS_TOKEN_EXPIRED = 9404
# Token geçersiz/süresi dolmuş/yetkisiz: yeniden giriş yapılarak düzelir
STATUS_RELOGIN = {9403, STATUS_TOKEN_EXPIRED, 9406}


class NintendoAuthError(Exception):
    pass


class CoralError(Exception):
    def __init__(self, status, message):
        super().__init__(f"Coral status {status}: {message}")
        self.status = status


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


# ---------------------------------------------------------------- OAuth -----
def build_login_url() -> tuple[str, str, str]:
    """(url, code_verifier, state) döndürür."""
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    state = _b64url(secrets.token_bytes(36))
    params = {
        "state": state,
        "redirect_uri": REDIRECT_URI,
        "client_id": NA_CLIENT_ID,
        "scope": SCOPES,
        "response_type": "session_token_code",
        "session_token_code_challenge": challenge,
        "session_token_code_challenge_method": "S256",
        "theme": "login_form",
    }
    return f"{ACCOUNTS_BASE}/authorize?{urllib.parse.urlencode(params)}", verifier, state


def parse_redirect(link: str, expected_state: Optional[str] = None) -> str:
    """npf71b963c1b7b6d119://auth#session_token_code=...&state=... bağlantısından kodu çıkarır."""
    link = link.strip()
    frag = urllib.parse.urlsplit(link).fragment or link.partition("#")[2]
    q = urllib.parse.parse_qs(frag)
    code = (q.get("session_token_code") or [None])[0]
    if not code:
        raise NintendoAuthError("Bağlantıda session_token_code bulunamadı. "
                                "'Bu kişiyi seç' butonuna sağ tıklayıp bağlantıyı kopyalayın.")
    if expected_state and (q.get("state") or [None])[0] != expected_state:
        raise NintendoAuthError("state eşleşmiyor: eski bir giriş bağlantısı yapıştırılmış olabilir.")
    return code


def exchange_session_token(code: str, verifier: str, timeout: int = 20) -> str:
    r = requests.post(f"{ACCOUNTS_BASE}/api/session_token", data={
        "client_id": NA_CLIENT_ID,
        "session_token_code": code,
        "session_token_code_verifier": verifier,
    }, timeout=timeout)
    if r.status_code != 200 or "session_token" not in r.text:
        raise NintendoAuthError(f"session_token alınamadı: HTTP {r.status_code}: {r.text[:300]}")
    return r.json()["session_token"]


# ---------------------------------------------------------------- Models ----
@dataclass
class Friend:
    nsa_id: str
    name: str
    image: str
    state: str
    game_name: str
    game_image: str
    shop_uri: str
    updated_at: int
    total_play_minutes: int

    @classmethod
    def from_json(cls, d: dict) -> "Friend":
        p = d.get("presence") or {}
        g = p.get("game") or {}
        return cls(
            nsa_id=str(d.get("nsaId", "")),
            name=d.get("name", "?"),
            image=d.get("imageUri", ""),
            state=p.get("state", "OFFLINE"),
            game_name=g.get("name", ""),
            game_image=g.get("imageUri", ""),
            shop_uri=g.get("shopUri", ""),
            updated_at=int(p.get("updatedAt") or 0),
            total_play_minutes=int(g.get("totalPlayTime") or 0),
        )

    @property
    def is_playing(self) -> bool:
        return self.state in ("ONLINE", "PLAYING") and bool(self.game_name)


# ---------------------------------------------------------------- Client ----
class NsoClient:
    def __init__(self, session_token: str, provider: FProvider, app_version: str = "",
                 use_encryption: Optional[bool] = None, endpoints: Optional[dict] = None,
                 timeout: int = 20):
        if not session_token:
            raise NintendoAuthError("session_token yok: önce 'Nintendo hesabına giriş yap'.")
        self.session_token = session_token
        self.provider = provider
        self.app_version = app_version or provider.latest_version() or DEFAULT_NSO_VERSION
        self.use_encryption = provider.supports_encryption if use_encryption is None else use_encryption
        self.endpoints = {**DEFAULT_ENDPOINTS, **(endpoints or {})}
        self.timeout = timeout
        self.s = requests.Session()
        self.coral_token: Optional[str] = None
        self.coral_expiry = 0.0
        self.na_id: Optional[str] = None
        self.coral_user_id: Optional[str] = None
        log.info("NsoClient: sağlayıcı=%s sürüm=%s şifreleme=%s",
                 provider.name, self.app_version, self.use_encryption)

    # -- Nintendo Account --
    def _na_tokens(self) -> tuple[str, str]:
        r = self.s.post(f"{ACCOUNTS_BASE}/api/token", json={
            "client_id": NA_CLIENT_ID,
            "session_token": self.session_token,
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer-session-token",
        }, timeout=self.timeout)
        if r.status_code != 200:
            raise NintendoAuthError(f"Nintendo token hatası HTTP {r.status_code}: {r.text[:300]} "
                                    "(session_token geçersizse yeniden giriş yapın)")
        d = r.json()
        return d["access_token"], d["id_token"]

    def _na_user(self, access_token: str) -> dict:
        r = self.s.get(f"{NA_API_BASE}/users/me",
                       headers={"Authorization": f"Bearer {access_token}"}, timeout=self.timeout)
        if r.status_code != 200:
            raise NintendoAuthError(f"users/me HTTP {r.status_code}: {r.text[:300]}")
        return r.json()

    # -- Coral (başlıklar nxapi src/api/coral.ts ile aynı) --
    @property
    def _znca_ua(self) -> str:
        return f"com.nintendo.znca/{self.app_version}(Android/{ANDROID_VERSION})"

    def _send(self, url: str, body, headers: dict, token: Optional[str]) -> dict:
        """body: dict (JSON) ya da zaten şifrelenmiş bytes."""
        headers = dict(headers)
        try:
            if self.use_encryption:
                raw = body if isinstance(body, (bytes, bytearray)) else \
                    self.provider.encrypt_request(url, token, json.dumps(body), self.app_version)
                headers["Content-Type"] = "application/octet-stream"
                headers["Accept"] = "application/octet-stream,application/json"
                r = self.s.post(url, data=raw, headers=headers, timeout=self.timeout)
            else:
                headers["Content-Type"] = "application/json; charset=utf-8"
                headers["Accept"] = "application/json"
                r = self.s.post(url, data=json.dumps(body), headers=headers, timeout=self.timeout)
        except requests.RequestException as e:
            raise CoralError("network", str(e)) from e

        ctype = r.headers.get("Content-Type", "")
        if not ctype.lower().startswith("application/json"):
            raise CoralError(f"HTTP {r.status_code}", f"beklenmeyen yanıt türü '{ctype}': {r.text[:200]}")
        try:
            data = self.provider.decrypt_response(r.content, self.app_version) if self.use_encryption \
                else r.json()
        except ValueError:
            raise CoralError(f"HTTP {r.status_code}", r.text[:300])
        status = data.get("status")
        if status != STATUS_OK:
            raise CoralError(status, data.get("errorMessage", data))
        return data

    def _authenticate(self, path: str, parameter: dict, coral_user_id: Optional[str]) -> dict:
        """Login ve GetToken için ortak akış (nxapi coral.ts ile aynı)."""
        id_token = parameter["naIdToken"]
        url = CORAL_BASE + path
        headers = {"X-Platform": "Android", "X-ProductVersion": self.app_version, "User-Agent": self._znca_ua}
        if self.use_encryption:
            fr = self.provider.generate(id_token, 1, self.na_id, self.app_version, coral_user_id=coral_user_id,
                                        encrypt_token_request={"url": url, "parameter": parameter})
            if fr.encrypted_token_request:
                body = b64decode_any(fr.encrypted_token_request)
            else:  # sağlayıcı gövdeyi şifrelemediyse kendimiz doldurup şifreletiriz
                parameter.update(f=fr.f, timestamp=fr.timestamp, requestId=fr.request_id)
                body = {"parameter": parameter}
        else:
            fr = self.provider.generate(id_token, 1, self.na_id, self.app_version, coral_user_id=coral_user_id)
            parameter.update(f=fr.f, timestamp=fr.timestamp, requestId=fr.request_id)
            body = {"parameter": parameter}
        return self._send(url, body, headers, None)["result"]

    # -- Oturumu yeniden başlatmalar arasında saklama (gereksiz girişleri önler) --
    def _owner(self) -> str:
        return hashlib.sha256(self.session_token.encode()).hexdigest()[:16]

    def export_session(self) -> dict:
        if not self.coral_token:
            return {}
        return {"owner": self._owner(), "token": self.coral_token, "expiry": self.coral_expiry,
                "coral_user_id": self.coral_user_id, "app_version": self.app_version}

    def import_session(self, data: Optional[dict]) -> bool:
        """Kayıtlı oturum aynı hesaba ve sürüme aitse ve süresi dolmadıysa yükler."""
        d = data or {}
        if (d.get("owner") != self._owner() or d.get("app_version") != self.app_version
                or not d.get("token") or float(d.get("expiry", 0)) <= time.time()):
            return False
        self.coral_token = d["token"]
        self.coral_expiry = float(d["expiry"])
        self.coral_user_id = d.get("coral_user_id")
        return True

    def _store_credential(self, result: dict) -> None:
        cred = result["webApiServerCredential"]
        self.coral_token = cred["accessToken"]
        self.coral_expiry = time.time() + int(cred.get("expiresIn", 7200)) - 120
        self.coral_user_id = str((result.get("user") or {}).get("id", "")) or self.coral_user_id

    def login(self) -> None:
        """İlk girişte /Account/Login, sonrasında token yenilemek için /Account/GetToken kullanılır.

        Bir oturum API çağrısı yaptıktan sonra f servisi ikinci bir Login isteğini reddeder
        (invalid_encrypt_token_request_url); resmi uygulama da yenilemede GetToken kullanır.
        """
        access, id_token = self._na_tokens()
        user = self._na_user(access)
        self.na_id = user["id"]

        if self.coral_user_id:
            parameter = {"naIdToken": id_token, "timestamp": 0, "requestId": "", "f": ""}
            try:
                self._store_credential(self._authenticate(self.endpoints["renew"], parameter, self.coral_user_id))
                log.info("Coral token yenilendi")
                return
            except (FTokenError, CoralError) as e:
                if getattr(e, "status", None) == "network":
                    raise
                log.warning("Token yenilenemedi, yeniden giriş deneniyor: %s", e)

        # timestamp/requestId/f şifreli akışta f servisi tarafından doldurulur
        parameter = {"naIdToken": id_token, "language": user.get("language", "en-US"),
                     "timestamp": 0, "requestId": "", "f": ""}
        result = self._authenticate(self.endpoints["login"], parameter, None)
        self._store_credential(result)
        log.info("Coral girişi başarılı (token %ss geçerli)", result["webApiServerCredential"].get("expiresIn"))

    def call(self, path: str, parameter: Optional[dict] = None) -> dict:
        if not self.coral_token or time.time() > self.coral_expiry:
            self.login()
        url = CORAL_BASE + path
        body = {"parameter": parameter or {}}

        def headers():
            return {"Accept-Language": "en-GB", "User-Agent": self._znca_ua, "X-Platform": "Android",
                    "Authorization": f"Bearer {self.coral_token}",
                    "Pragma": "no-cache", "Cache-Control": "no-cache"}
        try:
            return self._send(url, body, headers(), self.coral_token)
        except CoralError as e:
            if e.status not in STATUS_RELOGIN:
                raise
            log.info("Coral token süresi dolmuş, yeniden giriş yapılıyor")
            self.login()
            return self._send(url, body, headers(), self.coral_token)

    def friends(self) -> list[Friend]:
        data = self.call(self.endpoints["friends"])
        return [Friend.from_json(f) for f in data["result"].get("friends", [])]
