"""The Octopus account number: from .env as before, or from the page's key, which wins."""

from app import config


def test_the_env_setting_still_works(monkeypatch):
    monkeypatch.setenv("WA_OCTOPUS_ACCOUNT", "A-1111AAAA")
    monkeypatch.setattr(config, "read_secret", lambda name, default="": "")
    assert config.Settings().octopus_account == "A-1111AAAA"


def test_the_key_saved_on_the_page_wins(monkeypatch):
    monkeypatch.setenv("WA_OCTOPUS_ACCOUNT", "A-1111AAAA")
    monkeypatch.setattr(config, "read_secret", lambda name, default="": "A-2222BBBB" if name == "octopus_account" else "")
    assert config.Settings().octopus_account == "A-2222BBBB"
