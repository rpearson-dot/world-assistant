"""The Sunsynk / Deye module: reading normalisation, the login signatures, and the slot-change safety checks."""

from __future__ import annotations

import pytest

from app.modules.sunsynk import api, cloud, config


def settings() -> dict:
    s = {"sn": "INV1", "sysWorkMode": "2", "allowRemoteControl": "1", "mondayOn": "1"}
    for n, (t, cap, p) in enumerate(
        [
            ("00:00", 20, 0),
            ("04:00", 80, 5000),
            ("07:00", 20, 0),
            ("13:00", 90, 5000),
            ("16:00", 20, 0),
            ("22:00", 60, 5000),
        ],
        1,
    ):
        s |= {f"sellTime{n}": t, f"cap{n}": str(cap), f"sellTime{n}Pac": str(p), f"time{n}on": "1" if p else "0",
              f"sellTime{n}on": "0", f"genTime{n}on": "0"}  # fmt: skip
    return s


def test_reading_keeps_the_sign_convention_and_balances() -> None:
    r = cloud.reading({"pv": {"pac": 3000, "etoday": 9.5}, "grid": {"pac": -500}, "battery": {"power": -1000, "soc": 71},
                       "load": {"totalPower": 1500, "dailyUsed": 12.3}, "inverter": {"pac": 3000}})  # fmt: skip
    assert r["pv_w"] == 3000 and r["grid_w"] == -500 and r["battery_w"] == -1000 and r["soc"] == 71
    assert cloud.balance_w(r) == 0.0  # 3000 - 500 - 1000 - 1500


def test_reading_tolerates_missing_and_silly_values() -> None:
    r = cloud.reading({"battery": {"soc": 400, "power": "x"}})
    assert r["soc"] is None and r["battery_w"] is None and cloud.balance_w(r) is None


def test_login_signatures_are_stable() -> None:
    assert (
        cloud.sign_key(1, "sunsynk") == cloud.sign_key(1, "sunsynk")
        and len(cloud.sign_key(1, "sunsynk")) == 32
    )
    assert cloud.sign_token(1, "ABCDEFGHIJKL") != cloud.sign_token(2, "ABCDEFGHIJKL")


def test_the_password_is_encrypted_with_the_cloud_key() -> None:
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = (
        key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    body = "".join(pub.strip().splitlines()[1:-1])
    out = cloud.encrypt_password(body, "p@ss")
    assert key.decrypt(base64.b64decode(out), PKCS1v15()) == b"p@ss"


def test_the_slots_are_read_with_their_end_times() -> None:
    v = config.view(settings())
    assert v["slots"][1] == {"n": 2, "start": "04:00", "end": "07:00", "target_soc": 80, "power_w": 5000, "grid_charge": True,
                             "discharge": False, "generator": False}  # fmt: skip
    assert v["slots"][5]["end"] == "00:00"  # slot 6 runs on to slot 1's start
    assert v["mode"] and v["writable"]["slots"] and v["days"] == ["mon"]


def test_a_change_builds_the_whole_timer_group() -> None:
    plan = config.check(settings(), [{"n": 2, "start": "03:30", "target_soc": 90}])
    assert plan["updates"] == {"sellTime2": "03:30", "cap2": 90}
    assert (
        plan["payload"]["sn"] == "INV1"
        and plan["payload"]["cap4"] == "90"
        and "sellTime6" in plan["payload"]
    )


@pytest.mark.parametrize("change,why", [
    ({"n": 7, "start": "04:00"}, "1 to 6"), ({"n": 2, "start": "4am"}, "time such as"), ({"n": 2, "target_soc": 120}, "0 to 100"),
    ({"n": 2, "power_w": 9000}, "0 to 5000"), ({"n": 2, "start": "08:00"}, "time order"), ({"n": 2, "start": "04:00"}, "already has"),
])  # fmt: skip
def test_unsafe_or_pointless_changes_are_refused(change: dict, why: str) -> None:
    with pytest.raises(ValueError, match=why):
        config.check(settings(), [change])


def test_a_deye_slot_flag_uses_its_own_key() -> None:
    s = {
        k: v
        for k, v in settings().items()
        if not k.endswith("on") or k.startswith(("time", "gen", "monday"))
    }
    for n in range(1, 7):
        s[f"sellTime{n}En"] = "0"
    assert config.check(s, [{"n": 3, "discharge": True}])["updates"] == {"sellTime3En": 1}


def test_a_missing_slot_set_is_not_written() -> None:
    with pytest.raises(ValueError, match="six timer slots"):
        config.check({"sn": "X", "sysWorkMode": "1"}, [{"n": 1, "target_soc": 50}])


def test_confirmation_needs_the_inverter_to_show_the_change() -> None:
    assert config.confirmed({"cap2": "90"}, {"cap2": 90}) and not config.confirmed(
        {"cap2": "80"}, {"cap2": 90}
    )


def test_the_sentence_says_what_the_house_is_doing() -> None:
    t = api.say({"pv_w": 3000, "load_w": 1500, "grid_w": -1200, "battery_w": 0, "soc": 80})
    assert "solar 3.0 kW" in t and "exporting 1.2 kW" in t and "battery 80% idle" in t


def test_shadow_mode_checks_and_records_but_never_sends(monkeypatch) -> None:
    import asyncio
    from types import SimpleNamespace

    from app.modules.sunsynk import api as A

    sent, rec = [], []

    class Conn:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, q, p=None):
            if "sunsynk_write" in str(q) and "INSERT" in str(q):
                rec.append(p["o"])
            return SimpleNamespace(scalar=lambda: None)

    engine = SimpleNamespace(connect=lambda: Conn(), begin=lambda: Conn())

    async def fake_settings(conn):
        return {**A.DEFAULTS, "serials": ["INV1"]}

    async def fake_client(eng, http):
        return object(), {}

    async def fake_read(c, sn):
        return settings()

    async def fake_write(c, sn, payload):
        sent.append(payload)

    monkeypatch.setattr(A, "settings", fake_settings)
    monkeypatch.setattr(A, "_client", fake_client)
    monkeypatch.setattr(A.cloud, "read_settings", fake_read)
    monkeypatch.setattr(A.cloud, "write_settings", fake_write)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
    out = asyncio.run(
        A.put_slots(req, A.SlotsIn(slots=[A.SlotChange(n=2, target_soc=90)], send=True))
    )
    assert (
        out["sent"] is False
        and sent == []
        and out["updates"] == {"cap2": 90}
        and "shadow" in rec[-1]
    )


def test_serials_come_from_the_key(monkeypatch):
    monkeypatch.setattr(
        api, "read_secret", lambda k: "2305012345, 2305099999 bad!" if k == "sunsynk_serial" else ""
    )
    assert api.serials_from_key() == ["2305012345", "2305099999"]
    monkeypatch.setattr(api, "read_secret", lambda k: "")
    assert api.serials_from_key() == []
