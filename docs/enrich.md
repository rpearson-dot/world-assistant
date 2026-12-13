# Who is behind a place (`enrich`)

A self-contained module. Other modules reach it only through registry points (`graph.contribute`, `here.parts`) or its endpoints under `/v1/enrich`.

## Keys (Setup page)
| Key | Source | Notes |
|---|---|---|
| `companies_house_api_key` | Companies House | Free. Basic auth, key as username. 600 requests per 5 minutes, shared across the module. |
| `land_registry_api_key` | HM Land Registry, "Use land and property data" | Free. Create an account on use-land-property-data.service.gov.uk, agree the CCOD and OCOD licences, and copy the API key. Optional: it saves downloading the monthly files by hand. |
| `charity_commission_api_key` | Charity Commission | Free. Optional; adds charities and trustees. |
| `guardian_api_key` | Guardian Open Platform | Free developer key, non-commercial use. Optional. Headline, outlet, date and link are kept, nothing else. |

Planning (planning.data.gov.uk, and planning applications from PlanIt, which gathers about 420 councils' planning portals) and GDELT need no key. PlanIt is asked at most once a week per point and paced to one request every five seconds. GDELT is paced to about one request per five seconds. An empty planning result never means "none": council coverage varies.

## What it records
- Organisations matched to venues, food businesses and saved places, with a confidence (exact, likely, possible). Treat "possible" as a lead, not a fact.
- Dated changes read from the registers (officers, control, status, charges, address moves). A **possible change of ownership** needs a different party to begin and cease control within 120 days, and is never raised for a company formed within 120 days.
- A nightly job (05:40) re-reads stale companies and seeds new ones near saved places, unlinked venues and food businesses.

## Land Registry company-owned land
**With the key (nothing to download).** Put `land_registry_api_key` on the Setup page. Each morning (06:25) the worker asks the service which full file CCOD and OCOD now have, skips a month already loaded and otherwise downloads, unzips and loads it. `POST /v1/enrich/titles/sync` (the "Fetch the Land Registry files now" button on the Modules page) does the same at once, in the background (a new month takes a few minutes); the Modules page then shows its result as the last run. The key goes only in the Authorization header of the service's own API; the file is fetched from the temporary signed link the service gives, with no key. One dataset failing (for example its licence is not agreed on your account) does not stop the other.

**How a big file is loaded.** The files hold millions of rows (CCOD is about 1.5 GB unzipped), so the load goes in steps: the rows are copied into a staging table in committed chunks of 50,000, the count is saved after each, and only when the last chunk is in does one short step replace the live rows, placing each by its postcode. A restart part-way does not lose the work: the worker starts the fetch again at once, the same month's file is downloaded again (about a minute) and the rows already staged are skipped. Nothing reads a half-loaded dataset, and a failure before the swap changes nothing. While it runs, the Modules page shows where it has got to (`ccod: 1,250,000 rows read, 214 s`), the log says the same, and a second load of the same dataset is refused until the first ends. The download has an overall limit of 30 minutes.

**By hand.** Load the monthly FULL file (CCOD for UK companies, OCOD for overseas) once a month:

    curl -X PUT --data-binary @CCOD_FULL_YYYY_MM.csv -H "Authorization: Bearer $TOKEN" https://HOST/v1/enrich/titles/ccod
    python -m app.modules.enrich.titles CCOD_FULL_YYYY_MM.csv ccod   # or from the command line

The data carries address-data licence conditions; keep it to your own use.


## Registered leases and restrictive covenants
Two more datasets from the same service, fetched by the same morning job with the same key once you have agreed their licences on your account:

- **Registered Leases** (`leases`): one row per registered lease and address: the date and term of the lease and whether the register limits selling or subletting it. The place profile lists the newest within 120 m ("Registered leases here"). The data holds no names.
- **Restrictive Covenants** (`res_cov`): one row per registered title (and address) that has a covenant recorded against it. The profile says how many titles within 120 m have one and lists a few; the data says a covenant exists, never what it restricts.

Neither file has coordinates, so each record is placed at its postcode (the local Code-Point table, as for the ownership files): a neighbouring property can appear, and the profile says so. The files are large (millions of rows) and are replaced whole each month in one transaction, so a failed file changes nothing. A load that was cut short carries on from where it was only if the staged rows are still there (an unclean Postgres stop empties them), and the rows are never replaced by fewer than the file had; a file whose table has since lost most of its rows is loaded again by the next morning's run. A dataset whose licence is not agreed is reported on the Modules page as that run's problem and does not stop the others. By hand: `PUT /v1/enrich/titles/leases` or `/res_cov` with the FULL file as the body, or `python -m app.modules.enrich.records FILE.csv`.
## Land Registry Price Paid Data (what properties sold for)
**Fetched for you (no key).** The **Fetch the Price Paid sales now** button on the Modules page (`POST /v1/enrich/sales/fetch`) downloads the last ten years' yearly files from the Land Registry's price paid host (`price-paid-data.publicdata.landregistry.gov.uk/pp-YYYY.csv`, about 1.5 GB for ten years) and loads them oldest first. It runs in the background and the Modules page shows where it has got to; one year failing does not stop the others. A year already loaded is not fetched again, except this year's and last year's, which are fetched again when the copy is over 25 days old. The worker does the same each Sunday morning. Only that host is fetched, over HTTPS, and a file over 1 GB is refused.

**By hand.** Download from gov.uk "Price paid data downloads" (Open Government Licence v3.0): a file for each year (115 to 230 MB), the monthly update (changes and deletions to earlier months) or the complete file since 1995. The files are CSV with no heading row.

    curl -X PUT --data-binary @pp-2025.csv -H "Authorization: Bearer $TOKEN" https://HOST/v1/enrich/sales
    docker compose exec api python -m app.modules.enrich.sales /path/in/the/container/pp-complete.csv

The complete file is millions of rows and larger than the 2 GB the upload accepts: copy it onto the server and use the second command. Loading adds to what is held, so yearly files and monthly updates build up one table; a changed record replaces its sale and a deleted one is removed. Each batch of 5,000 is its own transaction (with its positions from the local Code-Point table), so a load that stops halfway keeps what it had and running it again carries on.

Here and "Who is behind this place" then show the sales within 150 m in the last ten years: each one's address, date, price and type, with the count and median. A sale is placed at its postcode's position, so it can be a few doors away. The data is public and is shown as it is; it holds no names of buyers or sellers and World Assistant joins it to no source of names. The licence limits the address data to personal or non-commercial use, so it stays on your own server.

## Privacy
Only public roles are read: directors, people with significant control and charity trustees, by name and role. Home addresses, birth dates and nationality are never read or stored. Do not use this to find where a private person lives or works.

## Not included
- The Gazette: its crawl rules (10 s apart, 9pm to 7am) do not suit a live lookup. Insolvency and similar notices are taken from Companies House filings instead.
- EPC data: the API could not be verified.
- Nothing has been run against live APIs yet; the first real lookups may need small adjustments to field names.
