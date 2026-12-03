"""Ani kapanma (elektrik kesintisi) sonrası ayar dosyasının korunması."""
import json

from nso_presence.config import Config


def make(tmp_path):
    cfg = Config(tmp_path / "config.json")
    cfg.set("session_token", "SECRET")
    return cfg


def test_save_writes_main_and_backup(tmp_path):
    cfg = make(tmp_path)
    for p in (cfg.path, cfg.backup_path):
        assert json.loads(p.read_text("utf-8"))["session_token"] == "SECRET"
    assert not list(tmp_path.glob("*.tmp"))


def test_empty_file_after_power_loss_is_restored_from_backup(tmp_path):
    cfg = make(tmp_path)
    cfg.path.write_bytes(b"")  # kesinti: dosya boş kaldı
    assert Config(cfg.path).get("session_token") == "SECRET"
    assert json.loads(cfg.path.read_text("utf-8"))["session_token"] == "SECRET"  # ana dosya onarıldı


def test_half_written_file_is_restored_and_kept_for_inspection(tmp_path):
    cfg = make(tmp_path)
    cfg.path.write_text('{"session_token": "SEC', "utf-8")
    assert Config(cfg.path).get("session_token") == "SECRET"
    assert len(list(tmp_path.glob("config.corrupt-*.json"))) == 1


def test_missing_main_file_uses_backup(tmp_path):
    cfg = make(tmp_path)
    cfg.path.unlink()  # değiştirme anında kesinti
    assert Config(cfg.path).get("session_token") == "SECRET"


def test_both_corrupt_never_overwrites_user_data(tmp_path):
    cfg = make(tmp_path)
    cfg.path.write_text("garbage", "utf-8")
    cfg.backup_path.write_text("garbage", "utf-8")
    c2 = Config(cfg.path)
    assert c2.get("session_token") == ""  # varsayılan
    assert len(list(tmp_path.glob("config.corrupt-*.json"))) == 1  # eski veri silinmedi


def test_backup_created_on_load_for_existing_install(tmp_path):
    (tmp_path / "config.json").write_text('{"session_token": "OLD"}', "utf-8")
    cfg = Config(tmp_path / "config.json")
    assert json.loads(cfg.backup_path.read_text("utf-8"))["session_token"] == "OLD"
