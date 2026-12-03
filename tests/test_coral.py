import base64
import urllib.parse

import pytest

from nso_presence.coral import Friend, NintendoAuthError, build_login_url, parse_redirect
from nso_presence.providers import b64decode_any


def test_login_url_uses_pkce():
    url, verifier, state = build_login_url()
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
    assert q["session_token_code_challenge_method"] == ["S256"]
    assert q["state"] == [state]
    assert len(verifier) >= 43


def test_parse_redirect_extracts_code_and_checks_state():
    _, _, state = build_login_url()
    link = f"npf71b963c1b7b6d119://auth#session_state=x&session_token_code=CODE&state={state}"
    assert parse_redirect(link, state) == "CODE"
    with pytest.raises(NintendoAuthError):
        parse_redirect(link, "other-state")
    with pytest.raises(NintendoAuthError):
        parse_redirect("npf71b963c1b7b6d119://auth#state=x")


def test_friend_from_json_playing():
    f = Friend.from_json({
        "nsaId": "abc", "name": "Player",
        "presence": {"state": "ONLINE", "updatedAt": 100,
                     "game": {"name": "Game", "imageUri": "https://img", "shopUri": "https://shop",
                              "totalPlayTime": 42}},
    })
    assert f.is_playing and f.game_name == "Game" and f.total_play_minutes == 42


def test_friend_from_json_offline_with_empty_game():
    f = Friend.from_json({"nsaId": "abc", "name": "Player", "presence": {"state": "OFFLINE", "game": {}}})
    assert not f.is_playing and f.game_name == ""


@pytest.mark.parametrize("encode", [base64.b64encode, base64.urlsafe_b64encode,
                                    lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")])
def test_b64decode_any(encode):
    data = bytes(range(250))
    assert b64decode_any(encode(data).decode()) == data


class _FakeProvider:
    name, supports_encryption = "fake", True

    def __init__(self):
        self.calls = []

    def latest_version(self):
        return "3.6.0"

    def generate(self, token, hash_method, na_id, app_version, coral_user_id=None, encrypt_token_request=None):
        self.calls.append((encrypt_token_request["url"], coral_user_id))
        from nso_presence.providers import FResult
        return FResult("f", "r", 0, base64.b64encode(b"x").decode())


def _client(send):
    from nso_presence.coral import NsoClient
    c = NsoClient("st", _FakeProvider())
    c._na_tokens = lambda: ("a", "id")
    c._na_user = lambda a: {"id": "na1", "language": "en-US"}
    c._send = send
    return c


def _ok(url, body, headers, token):
    return {"status": 0, "result": {"webApiServerCredential": {"accessToken": "T", "expiresIn": 7200},
                                    "user": {"id": 42}}}


def test_relogin_uses_get_token_with_coral_user_id():
    c = _client(_ok)
    c.login()
    c.login()
    assert c.provider.calls[0] == ("https://api-lp1.znc.srv.nintendo.net/v4/Account/Login", None)
    assert c.provider.calls[1] == ("https://api-lp1.znc.srv.nintendo.net/v4/Account/GetToken", "42")


def test_relogin_falls_back_to_login_when_renew_fails():
    from nso_presence.coral import CoralError

    def send(url, body, headers, token):
        if url.endswith("GetToken"):
            raise CoralError(9403, "nope")
        return _ok(url, body, headers, token)
    c = _client(send)
    c.coral_user_id = "42"
    c.login()
    assert [u.rsplit("/", 1)[1] for u, _ in c.provider.calls] == ["GetToken", "Login"]
    assert c.coral_token == "T"


def test_session_export_import_roundtrip():
    c = _client(_ok)
    c.login()
    saved = c.export_session()
    c2 = _client(_ok)
    assert c2.import_session(saved) and c2.coral_token == "T" and c2.coral_user_id == "42"
    from nso_presence.coral import NsoClient
    other = NsoClient("another-account", _FakeProvider())
    assert not other.import_session(saved)  # başka hesabın oturumu yüklenmez
    assert not c2.import_session({**saved, "expiry": 0})  # süresi dolmuş


def test_provider_raises_rate_limit_on_429(monkeypatch):
    from nso_presence.providers import NxapiZncaProvider, RateLimitError

    class R:
        status_code, text = 429, "slow down"
    p = NxapiZncaProvider()
    monkeypatch.setattr(p.session, "post", lambda *a, **k: R())
    with pytest.raises(RateLimitError):
        p.generate("t", 1, "n", "3.6.0")


@pytest.mark.parametrize("status", [9403, 9404, 9406])
def test_invalid_saved_token_triggers_relogin(status):
    from nso_presence.coral import CoralError
    calls = []

    def send(url, body, headers, token):
        calls.append(url.rsplit("/", 1)[1])
        if url.endswith("List") and len([c for c in calls if c == "List"]) == 1:
            raise CoralError(status, "bad token")
        if url.endswith("List"):
            return {"status": 0, "result": {"friends": []}}
        return _ok(url, body, headers, token)
    c = _client(send)
    c.coral_token, c.coral_expiry, c.coral_user_id = "OLD", 9e18, "42"  # kayıttan yüklenmiş
    assert c.friends() == []
    assert calls == ["List", "GetToken", "List"]
