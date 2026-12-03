from datetime import date, datetime, timedelta, timezone

from app.modules.graph import model, store


def test_plain_makes_dates_text_in_utc():
    odd = timezone(timedelta(seconds=-75))
    assert store.plain(datetime(1900, 1, 1, 12, 0, tzinfo=odd)).startswith("1900-01-01T12:01:15")
    assert store.plain(date(2026, 1, 2)) == "2026-01-02"
    assert store.plain(3) == 3


def test_group_nodes_and_rels_use_plain():
    t = datetime(2026, 1, 1, tzinfo=timezone(timedelta(seconds=30)))
    n = model.Node("Place", "a", {"when": t, "x": None})
    assert isinstance(store.group_nodes([n])["Place"][0]["props"]["when"], str)
    r = model.Rel("NEAR", ("Place", "a"), ("Place", "b"), {"at": t})
    assert isinstance(next(iter(store.group_rels([r]).values()))[0]["props"]["at"], str)
