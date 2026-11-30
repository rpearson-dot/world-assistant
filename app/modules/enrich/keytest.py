"""Do the enrich module's keys work? One small live read each: nothing is changed and no key is returned."""

from __future__ import annotations

from app.config import Settings


async def test_key(s: Settings) -> tuple[bool, str]:
    from app.modules.enrich.sources.charity.client import CharityCommission, CharityError
    from app.modules.enrich.sources.companieshouse.client import CompaniesHouse, CompaniesHouseError

    if not (s.companies_house_api_key or s.charity_commission_api_key or s.guardian_api_key or s.land_registry_api_key):
        return False, "No key set: add companies_house_api_key (free from developer.company-information.service.gov.uk)."
    said: list[str] = []
    ok = True
    if s.companies_house_api_key:
        try:
            async with CompaniesHouse(s.companies_house_api_key) as ch:
                got = await ch.search("tesco", 1)
            said.append(f"Companies House answered ({len(got)} result).")
        except CompaniesHouseError as exc:
            ok = False
            said.append(str(exc))
    if s.land_registry_api_key:
        from app.modules.enrich.sources.landregistry.client import LandRegistry, LandRegistryError

        try:
            async with LandRegistry(s.land_registry_api_key) as lr:
                names = await lr.datasets()
            said.append(f"The Land Registry service answered ({len(names)} datasets).")
        except LandRegistryError as exc:
            ok = False
            said.append(str(exc))
    if s.charity_commission_api_key:
        try:
            async with CharityCommission(s.charity_commission_api_key) as cc:
                got_c = await cc.search("oxfam")
            said.append(f"The Charity Commission answered ({len(got_c)} results).")
        except CharityError as exc:
            ok = False
            said.append(str(exc))
    if s.guardian_api_key:
        import httpx

        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.get("https://content.guardianapis.com/search", params={"q": "test", "page-size": 1, "api-key": s.guardian_api_key})
            good = r.status_code == 200
            ok = ok and good
            said.append("The Guardian answered." if good else f"The Guardian refused the key (HTTP {r.status_code}).")
        except httpx.HTTPError as exc:
            ok = False
            said.append(f"The Guardian could not be reached ({type(exc).__name__}).")
    return ok, " ".join(said)
