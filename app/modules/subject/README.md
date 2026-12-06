# Tell me about (`subject`)

Pick a place, an organisation or a public figure and see what is known about it as a small graph: the registers, official feeds and social chatter, each finding with how far to trust it. Public figures only from Wikipedia and Wikidata (and, for Members of Parliament, UK Parliament); no private individuals.

Needs no key of its own. Companies and charities need the Companies House and Charity Commission keys (Who is behind a place).

| | |
|---|---|
| Role | Output: gets things to you |
| Reads | Wikidata and Wikipedia (public figures, organisations, places); Who is behind a place; Social chatter; Here |
| Uses when there | [enrich](../enrich/), [buzz](../buzz/), [here](../here/), [graph](../graph/) |
| Endpoints | `/v1/subject` |
| Assistant tools | `tell_me_about` |
| Plugs into | `assistant.tools` |

## Files

- `graph.py`: Findings about a subject as a small graph, in the shape the graph page draws.
- `plan.py`: Gathering what is known about one subject, from the modules that hold it. Every source fails soft: a source that is down or not set up becomes a line in...
- `resolve.py`: Turning words into a typed subject: the candidates to choose from.
- `sources/parliament/client.py`: UK Parliament's Members API (no key; Open Parliament Licence v3.0): a Member of either House, by Parliament's own id.
- `sources/site/client.py`: Reading a company's own website, carefully. The address comes from Wikidata (the company's official website), never from a user.
- `sources/site/normalise.py`: A company's own web page as plain dicts. Pure: no network.
- `sources/wikidata/client.py`: Wikidata and Wikipedia reads (no key; a descriptive User-Agent is asked for). Errors never carry more than the status.
- `sources/wikidata/normalise.py`: Wikidata and Wikipedia answers, reduced to what the "Tell me about" tab shows.
- `subject.py`: Tell me about: pick what you mean, then see what is known about it as a small graph.
- `tools.py`: The assistant's tool for this module: "tell me about ...".

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
