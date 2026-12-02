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
