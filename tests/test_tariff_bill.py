"""An energy bill in the inbox compared in (a pretend) Tariff Compare: its words sent with it, its tariffs compared
against without being saved (it may be another house's), and the answer kept without its postcode or meter numbers."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from tests.test_inbox import PA, _people
from tests.test_inbox import db as inbox_db  # noqa: F401 - a fixture

BILL = ("From: Supplier <bills@example.test>\nSubject: Your energy bill\n\nAbout your tariff\nElectricity tariff name Standard Variable\n"
        "Unit rate 27.044p/kWh\nScan this code when comparing tariffs\n")  # fmt: skip
TARIFF = {"supplier": "Brand", "name": "Standard Variable", "fuel": "electricity"}


class _S:
    def __init__(self, real: Any) -> None:
        self._real = real
        self.tariffcompare_url = "http://tc.test"
        self.tariffcompare_token = "tok"

    def __getattr__(self, k: str) -> Any:
        return getattr(self._real, k)


def test_a_bill_is_compared_in_tariff_compare(inbox_db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import config
    from app.modules.inbox import pipeline as P
    from app.modules.tariffs import bill

    asked: list[tuple[str, bytes]] = []

    def tc(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        asked.append((path, request.content))
        assert request.headers["authorization"] == "Bearer tok"
        if path.endswith("/bill"):
            return httpx.Response(200, json={"bill": {"postcode": "B1 1AA", "region": "E", "supplier": "Brand", "warnings": [],
                "fuels": {"electricity": {"tariff": "Standard Variable", "kwh": 2701, "unit_p": 27.044, "payment": "standard_credit",
                                          "meter": "single", "meter_number": "1412345678901"}}}, "tariffs": [TARIFF]})  # fmt: skip
        assert path.endswith("/compare")
        assert json.loads(request.content) == {"region": "E", "payment": "standard_credit", "economy7": False, "smart_meter": False,
                                               "annual": {"electricity": {"kwh": 2701}}, "current_tariffs": {"electricity": TARIFF}}  # fmt: skip
        return httpx.Response(200, json={"current_pounds": 900.0, "assumptions": [], "bundles": [
            {"electricity": {"supplier": "Other", "name": "Fix 12"}, "gas": None, "annual_pounds": 800.0, "saving_pounds": 100.0,
             "same_supplier": True}]})  # fmt: skip

    real = config.get_settings()
    monkeypatch.setattr(config, "get_settings", lambda: _S(real))

    async def tell(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(P, "_tell", tell)

    async def go() -> None:
        engine = create_async_engine(inbox_db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS})
            mid = (await P.paste(engine, PA, BILL))["id"]
            async with httpx.AsyncClient(transport=httpx.MockTransport(tc)) as client:
                out = await bill.compare(engine, mid, client)
            assert [p.rsplit("/", 1)[1] for p, _ in asked] == ["bill", "compare"]  # nothing saved in Tariff Compare
            assert out["now_pounds"] == 900.0 and out["best"][0]["electricity"] == "Other Fix 12" and out["best"][0]["saving"] == 100.0
            assert "B1 1AA" not in json.dumps(out) and "1412345678901" not in json.dumps(out)
            assert b"About+your+tariff" in asked[0][1]  # its words go with it (a form, with no PDF attached)
            assert [o["message_id"] for o in await bill.latest(engine)] == [mid]
            assert "saves £100" in bill.said(out)
            with pytest.raises(LookupError):
                await bill.compare(engine, 999999)
        finally:
            await engine.dispose()

    asyncio.run(go())
