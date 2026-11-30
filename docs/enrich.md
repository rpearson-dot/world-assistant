# Who is behind a place (`enrich`)

A self-contained module. Other modules reach it only through registry points (`graph.contribute`, `here.parts`) or its endpoints under `/v1/enrich`.

## Keys (Setup page)
| Key | Source | Notes |
|---|---|---|
| `companies_house_api_key` | Companies House | Free. Basic auth, key as username. 600 requests per 5 minutes, shared across the module. |
| `charity_commission_api_key` | Charity Commission | Free. Optional; adds charities and trustees. |
| `guardian_api_key` | Guardian Open Platform | Free developer key, non-commercial use. Optional. Headline, outlet, date and link are kept, nothing else. |

Planning (planning.data.gov.uk) and GDELT need no key. GDELT is paced to about one request per five seconds. An empty planning result never means "none": council coverage varies.

## What it records
- Organisations matched to venues, food businesses and saved places, with a confidence (exact, likely, possible). Treat "possible" as a lead, not a fact.
- Dated changes read from the registers (officers, control, status, charges, address moves). A **possible change of ownership** needs a different party to begin and cease control within 120 days, and is never raised for a company formed within 120 days.
- A nightly job (05:40) re-reads stale companies and seeds new ones near saved places, unlinked venues and food businesses.

## Land Registry company-owned land
Load the monthly FULL file (CCOD for UK companies, OCOD for overseas) once a month:

    curl -X PUT --data-binary @CCOD_FULL_YYYY_MM.csv -H "Authorization: Bearer $TOKEN" https://HOST/v1/enrich/titles/ccod
    python -m app.modules.enrich.titles CCOD_FULL_YYYY_MM.csv ccod   # or from the command line

The data carries address-data licence conditions; keep it to your own use.

## Privacy
Only public roles are read: directors, people with significant control and charity trustees, by name and role. Home addresses, birth dates and nationality are never read or stored. Do not use this to find where a private person lives or works.

## Not included
- The Gazette: its crawl rules (10 s apart, 9pm to 7am) do not suit a live lookup. Insolvency and similar notices are taken from Companies House filings instead.
- EPC data: the API could not be verified.
- Nothing has been run against live APIs yet; the first real lookups may need small adjustments to field names.
