# Tell me about (`subject`)

Pick a place, an organisation, a public figure or a website and see what is known about it as a small graph: the registers, official feeds, social chatter, and for a website its registration, email and hosting and the sites tied to it, each finding with how far to trust it, and a summary report to print or copy. Public figures only from Wikipedia and Wikidata (and, for Members of Parliament, UK Parliament); no private individuals.

Needs no key of its own. Companies and charities need the Companies House and Charity Commission keys (Who is behind a place). Films and TV need a free TMDB key (non-commercial; data credited to TMDB); books (Open Library) and music (MusicBrainz) need none.

| | |
|---|---|
| Role | Output: gets things to you |
| Reads | Wikidata and Wikipedia (public figures, organisations, places); Who is behind a place; Social chatter; Here |
| Keys | `tmdb_api_key` |
| Uses when there | [enrich](../enrich/), [buzz](../buzz/), [here](../here/), [graph](../graph/) |
| Endpoints | `/v1/subject`, `/subject` |
| Assistant tools | `tell_me_about` |
| Plugs into | `assistant.tools` |

## Files

- `graph.py`: Findings about a subject as a small graph, in the shape the graph page draws.
- `plan.py`: Gathering what is known about one subject, from the modules that hold it. Every source fails soft: a source that is down or not set up becomes a line in...
- `plan_media.py`: Books, films, TV, music and games in Tell me about.
- `plan_web.py`: A website as a subject: who registered it and when, who runs its email and DNS, how well its email is protected from forgery, what it is built with and...
- `report.py`: A Tell me about answer as a summary report: the subject, the summary, then what was found grouped by where it came from, each with how far to trust it and...
- `report_page.py`: The summary report page (/subject/report?id=...): one Tell me about answer laid out to read, print or save as a PDF, or copy as text. Holds no data and...
- `resolve.py`: Turning words into a typed subject: the candidates to choose from.
- `sources/media/client.py`: Books, films, TV and music for Tell me about: Open Library (books; no key, CC0 data), TMDB (films and TV; a free non-commercial key, credited to TMDB) and...
- `sources/media/normalise.py`: Books, films, TV and music as plain dicts. Pure: no network.
- `sources/parliament/client.py`: UK Parliament's Members API (no key; Open Parliament Licence v3.0): a Member of either House, by Parliament's own id.
- `sources/site/client.py`: Reading a company's own website, carefully. The address comes from Wikidata (the company's official website), never from a user.
- `sources/site/normalise.py`: A company's own web page as plain dicts. Pure: no network.
- `sources/web/client.py`: Reading a website's public footprint: its DNS records (asked directly, no third party), its registration (RDAP, the registry's own record that replaced...
- `sources/web/normalise.py`: A website's public footprint as plain dicts. Pure: no network.
- `sources/wikidata/client.py`: Wikidata and Wikipedia reads (no key; a descriptive User-Agent is asked for). Errors never carry more than the status.
- `sources/wikidata/normalise.py`: Wikidata and Wikipedia answers, reduced to what the "Tell me about" tab shows.
- `subject.py`: Tell me about: pick what you mean, then see what is known about it as a small graph.
- `tools.py`: The assistant's tool for this module: "tell me about ...".

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
