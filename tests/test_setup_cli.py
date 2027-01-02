"""The command-line walk reads the same checklist as the Setup page."""

from app import setup_cli

SETUP = {
    "you": [{"name": "Your home", "state": "ready"}, {"name": "Notifications", "state": "off", "note": "No ntfy server"}],
    "keys": [{"name": "Octopus", "category": "energy", "enabled": True, "missing_keys": ["octopus_api_key"], "unlocks": "tariff"},
             {"name": "Fuel", "category": "transport", "enabled": False, "missing_keys": ["fuel_key"]}],
    "free": [{"name": "Buses", "category": "transport", "enabled": True, "missing_keys": []}],
}


def test_core_lines_say_what_is_wrong():
    out = setup_cli.lines(SETUP)
    assert out[0] == "  ✓ Your home" and out[1] == "  - Notifications (No ntfy server)"


def test_only_modules_that_are_on_and_missing_a_key_are_asked_about():
    assert [x["name"] for x in setup_cli.todo(SETUP)] == ["Octopus"]


def test_the_walk_asks_only_the_house_settings_nobody_has_answered():
    from app import setup_cli

    got = setup_cli.questions({"settings": [{"key": "a", "answered": True}, {"key": "b", "answered": False}]})
    assert [s["key"] for s in got] == ["b"]
    assert setup_cli.questions({}) == []


def test_a_key_is_asked_for_in_words_and_an_address_is_shown_as_it_is_typed():
    what, hide = setup_cli.asking("photoprism_url")
    assert "address" in what and "http://" in what and not hide
    what, hide = setup_cli.asking("photoprism_token")
    assert "app password" in what and hide and "photoprism_" not in what
    assert setup_cli.asking("not_known") == ("not_known", True)
