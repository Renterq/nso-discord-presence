import os
import tempfile
import time

import requests

from nso_presence.config import Config
from nso_presence.coral import Friend
from nso_presence.engine import Engine
from nso_presence.providers import FTokenError, RateLimitError


class FakeRPC:
    def __init__(self):
        self.calls = []

    def update(self, client_id, **kw):
        self.calls.append(("update", kw))

    def clear(self):
        self.calls.append(("clear",))

    def close(self):
        pass


class FakeClient:
    def __init__(self, friends=None, error=None):
        self._friends, self._error = friends or [], error

    def friends(self):
        if self._error:
            raise self._error
        return self._friends

    def export_session(self):
        return {"token": "T"}


def make_engine():
    cfg = Config(os.path.join(tempfile.mkdtemp(), "config.json"))
    cfg.set("discord_client_id", "123")
    notes = []
    eng = Engine(cfg, notify=lambda t, m: notes.append(t))
    eng.rpc = FakeRPC()
    return eng, cfg, notes


def playing_friend(updated_at):
    return Friend.from_json({"nsaId": "n1", "name": "Main", "presence": {
        "state": "ONLINE", "updatedAt": updated_at,
        "game": {"name": "Game", "imageUri": "https://img", "shopUri": "https://shop"}}})


def test_local_mode_pushes_selected_game():
    eng, cfg, _ = make_engine()
    eng._handle("local_game", (0,))
    kind, kw = eng.rpc.calls[-1]
    assert kind == "update" and kw["title"] == cfg.get("local_games")[0]["name"]


def test_coral_mode_shows_tracked_friend_game():
    eng, cfg, _ = make_engine()
    started = int(time.time()) - 600
    eng.client = FakeClient([playing_friend(started)])
    eng._handle("track", ("n1", "Main"))
    eng._handle("mode", ("coral",))
    kw = [c for c in eng.rpc.calls if c[0] == "update"][-1][1]
    assert kw["title"] == "Game" and kw["image"] == "https://img"
    assert abs(kw["start"] - started) < 5
    assert kw["button"]["url"] == "https://shop"


def test_pause_clears_presence():
    eng, _, _ = make_engine()
    eng._handle("local_game", (0,))
    eng._handle("pause", ())
    assert eng.rpc.calls[-1] == ("clear",) and eng.paused


def test_auth_error_notifies_once_and_backs_off():
    eng, cfg, notes = make_engine()
    cfg.set("mode", "coral")
    eng._make_client = lambda: FakeClient(error=FTokenError("denied"))
    eng._handle("refresh", ())
    eng._handle("refresh", ())
    assert len(notes) == 1
    assert eng.client is None  # sonraki deneme temiz oturumla başlar
    assert eng._next_poll - time.time() > 200


def test_network_error_retries_quietly():
    eng, cfg, notes = make_engine()
    cfg.set("mode", "coral")
    eng.client = FakeClient(error=requests.ConnectionError("offline"))
    eng._handle("refresh", ())
    assert not notes and eng._next_poll - time.time() < 70


def test_rate_limit_waits_long_and_keeps_client():
    eng, cfg, notes = make_engine()
    cfg.set("mode", "coral")
    eng.client = FakeClient(error=RateLimitError("429"))
    eng._handle("refresh", ())
    eng._handle("refresh", ())
    assert len(notes) == 1
    assert eng._next_poll - time.time() > 1700
    assert eng.client is not None


def test_successful_poll_saves_session_and_error_clears_it():
    eng, cfg, _ = make_engine()
    cfg.set("mode", "coral")
    eng.client = FakeClient([])
    eng._handle("refresh", ())
    assert cfg.get("coral_session") == {"token": "T"}
    eng.client = FakeClient(error=FTokenError("denied"))
    eng._handle("refresh", ())
    assert cfg.get("coral_session") == {}
