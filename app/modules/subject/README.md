# Tell me about (`subject`)

Pick a place, an organisation, a public figure, a website or a book, film or game and see what is known about it as a small graph: the registers, official feeds, social chatter; for a company where its shares trade, its group and a delayed share price; for a website whether it is the official one, its registration, email and hosting and the sites tied to it; each finding with how far to trust it, and a summary report to print or copy. A pasted email can be checked for whether it really came from who it says. Public figures only from Wikipedia and Wikidata (and, for Members of Parliament, UK Parliament); no private individuals.

Needs no key of its own. Companies and charities need the Companies House and Charity Commission keys (Who is behind a place). Films and TV need a free TMDB key (non-commercial; data credited to TMDB); books (Open Library) and music (MusicBrainz) need none. Share prices need a free Alpha Vantage key (covers London) or Twelve Data key (free covers US only); listings and groups (Wikidata, GLEIF) need none.

| | |
|---|---|
| Role | Output: gets things to you |
| Reads | Wikidata and Wikipedia (public figures, organisations, places); Who is behind a place; Social chatter; Here |
| Keys | `tmdb_api_key`, `alpha_vantage_api_key`, `twelve_data_api_key` |
| Uses when there | [enrich](../enrich/), [buzz](../buzz/), [here](../here/), [graph](../graph/) |
| Endpoints | `/v1/subject`, `/subject` |
| Assistant tools | `tell_me_about`, `check_email` |
| Plugs into | `assistant.tools` |

## Files

- `email_check.py`: Check an email: did it really come from who it says? From a pasted message (its headers, or the whole message as "Show original" or "View source" gives it).
- `graph.py`: Findings about a subject as a small graph, in the shape the graph page draws.
- `plan.py`: Gathering what is known about one subject, from the modules that hold it. Every source fails soft: a source that is down or not set up becomes a line in...
- `plan_company.py`: A company's listing and group: whether and where its shares trade (Wikidata, by the company's own item), its Legal Entity Identifier with the parent it...
- `plan_media.py`: Books, films, TV, music and games in Tell me about.
- `plan_web.py`: A website as a subject: whether it is the official website of who it claims to be (a verdict with its reasons), who registered it and when, who runs its...
- `report.py`: A Tell me about answer as a summary report: the subject, the summary, then what was found grouped by where it came from, each with how far to trust it and...
- `report_page.py`: The summary report page (/subject/report?id=...): one Tell me about answer laid out to read, print or save as a PDF, or copy as text. And the email check...
- `resolve.py`: Turning words into a typed subject: the candidates to choose from.
- `sources/markets/client.py`: Companies as legal entities and as listed shares.
- `sources/markets/normalise.py`: GLEIF records and price quotes reduced to what Tell me about shows. Pure: no network.
- `sources/media/client.py`: Books, films, TV and music for Tell me about: Open Library (books; no key, CC0 data), TMDB (films and TV; a free non-commercial key, credited to TMDB) and...
- `sources/media/normalise.py`: Books, films, TV and music as plain dicts. Pure: no network.
- `sources/parliament/client.py`: UK Parliament's Members API (no key; Open Parliament Licence v3.0): a Member of either House, by Parliament's own id.
- `sources/site/client.py`: Reading a company's own website, carefully. The address comes from Wikidata (the company's official website), never from a user.
- `sources/site/normalise.py`: A company's own web page as plain dicts. Pure: no network.
- `sources/web/client.py`: Reading a website's public footprint: its DNS records (asked directly, no third party), its registration (RDAP, the registry's own record that replaced...
- `sources/web/normalise.py`: A website's public footprint as plain dicts. Pure: no network.
- `sources/web/trust.py`: Is this website the one it claims to be? The signals, read from what the website, its certificate and the public lists say, and the verdict they add up to....
- `sources/wikidata/client.py`: Wikidata and Wikipedia reads (no key; a descriptive User-Agent is asked for). Errors never carry more than the status.
- `sources/wikidata/normalise.py`: Wikidata and Wikipedia answers, reduced to what the "Tell me about" tab shows.
- `subject.py`: Tell me about: pick what you mean, then see what is known about it as a small graph.
- `tools.py`: The assistant's tool for this module: "tell me about ...".

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
