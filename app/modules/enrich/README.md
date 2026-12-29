# Who is behind a place (`enrich`)

Who owns and runs the businesses and land around a place, from Companies House, HM Land Registry, the Charity Commission, planning.data.gov.uk and the press, and what has changed lately: on Here, in the graph and in the Events page.

Free keys: Companies House (who controls a company), the Charity Commission, the Guardian (non-commercial). Planning constraints and GDELT need none. Land Registry ownership: add its API key and the monthly files are fetched for you, or load them by hand (docs/enrich.md). A match is from names and postcodes and can be wrong.

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | Companies House (API); Charity Commission (API); planning.data.gov.uk; The Guardian Open Platform; GDELT |
| Keys | `companies_house_api_key`, `land_registry_api_key`, `charity_commission_api_key`, `guardian_api_key` |
| Uses when there | [food](../food/), [codepoint](../codepoint/), [events](../events/) |
| Endpoints | `/v1/enrich` |
| Scheduled jobs | `enrich_refresh`, `land_registry_sync`, `price_paid_sync` |
| Assistant tools | `who_is_behind`, `ownership_changes`, `place_profile` |
| Plugs into | `assistant.tools`, `key.test`, `graph.contribute`, `here.parts` |

## Files

- `bulk.py`: Loading one of the Land Registry's big monthly files (millions of rows) in steps that survive a restart.
- `changes.py`: Reading a company's register entry for what has changed: pure functions from the parsed entry to dated changes.
- `enrich.py`: Enrich: who is behind a place, from the public registers and the press (Companies House, HM Land Registry, the Charity Commission, planning.data.gov.uk, the...
- `graphpart.py`: What the enrich module adds to the knowledge graph: the organisations behind your places and venues, who owns land there, and what has changed. The graph...
- `herepart.py`: What the enrich module adds to Here (the extension point "here.parts"): one more part, which Here asks for the point like any other and shows as expandable...
- `jobs.py`: The worker job: read the companies World Assistant has met again, and look into new ones near your places.
- `keytest.py`: Do the enrich module's keys work? One small live read each: nothing is changed and no key is returned.
- `landsync.py`: Fetching the monthly Land Registry files (company ownership CCOD and OCOD, registered leases, restrictive covenants) with your key, and loading them.
- `match.py`: Matching a business to a register entry, and nothing else: pure functions, no network, no database.
- `profile.py`: Putting the sources together: a company's card, a business's "who is behind it", and a place's profile.
- `records.py`: Loading HM Land Registry's Registered Leases and Restrictive Covenants files (datasets `leases` and `res_cov`).
- `sales.py`: Loading HM Land Registry's Price Paid Data (what each property sold for).
- `salesync.py`: Fetching HM Land Registry's Price Paid Data (what properties sold for) without downloading it by hand.
- `sources/charity/client.py`: The Charity Commission's Register of Charities API (England and Wales): free, with a subscription key from api-portal.charitycommission.gov.uk, kept in the...
- `sources/charity/normalise.py`: The Charity Commission's register as plain dicts. Pure.
- `sources/companieshouse/client.py`: Companies House's public data API: free, with a key from developer.company-information.service.gov.uk (kept in the companies_house_api_key secret). The key...
- `sources/companieshouse/normalise.py`: Companies House's answers as plain dicts. Pure: nothing here touches the network or the database.
- `sources/landregistry/client.py`: HM Land Registry's "Use land and property data" API: the monthly company-ownership files without downloading them by hand.
- `sources/landregistry/normalise.py`: HM Land Registry's company-ownership data as plain dicts. Pure.
- `sources/landregistry/pricepaid.py`: HM Land Registry Price Paid Data as plain dicts. Pure.
- `sources/landregistry/records.py`: HM Land Registry's Registered Leases and Restrictive Covenants as plain dicts. Pure.
- `sources/planit/client.py`: PlanIt (planit.org.uk): planning applications from local councils' own planning portals, gathered in one place.
- `sources/planning/client.py`: planning.data.gov.uk: no key, Open Government Licence v3.0. Its guidance asks for polite rate-limiting between requests and has no batch endpoint, so every...
- `sources/planning/normalise.py`: planning.data.gov.uk (the Planning Data platform, Open Government Licence v3.0) as plain dicts. Pure.
- `sources/press/client.py`: Newspaper mentions: the Guardian's Open Platform (a free developer key for non-commercial use, kept in the guardian_api_key secret) and GDELT's DOC API (no...
- `sources/press/normalise.py`: Newspaper mentions as plain dicts. Pure.
- `store.py`: The SQL for the enrich module: what it keeps, in one place. Everything takes an open connection.
- `titles.py`: Loading HM Land Registry's company-ownership file (CCOD for UK companies, OCOD for overseas ones).
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
