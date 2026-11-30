# Tell me about (`subject`)

A self-contained module. On the graph page, a "Tell me about" row takes some words, offers typed candidates to pick from, and draws the choice as a new subject node with its findings around it. The existing graph is cleared for it; only things directly related (a company's linked places and changes) are brought in. Also `GET /v1/subject/resolve?q=` and `GET /v1/subject/graph?id=`, and the assistant tool `tell_me_about`.

## What it can be about
- **A place** (a saved place or an OpenStreetMap result): who is behind it and what constrains it (Who is behind a place), social chatter, and the official signals around it (bus disruptions, roads, floods, power, events, storm overflows, air quality).
- **An organisation**: a company (Companies House) or charity (Charity Commission): register card, control, charges, changes, and chatter near its registered office.
- **A public figure, organisation or place on Wikidata**: allowlisted Wikidata properties (occupation, positions held, party, employer, notable work, founded, headquarters, owner...) and the first two sentences of the English Wikipedia summary, with credit and a link.

**Chains.** For an organisation, what it is on Wikidata ("restaurant chain") is shown, and when OpenStreetMap has two or more places with exactly that name they are listed as locations (each opens in Here), at low-to-medium confidence: a name match can be a different business, and the map does not hold every branch. If nothing matches the words typed, they are tried again without a trailing word such as "restaurant" or "pub".

## Rules for people
- A person is shown only if they have an English Wikipedia article. Any other human is refused ("Nothing is shown about private individuals").
- Only the allowlisted properties are read; gender, religion, orientation, health, birth date and family are not in the list and so cannot appear (`tests/test_subject.py` checks this).
- No social-chatter lookup and no register lookup by a person's name.

## Confidence
Each finding is joined to the subject by a link carrying `level` (low, medium, high, or unrated) and its source. Links below high are drawn dashed; select a finding to see why. Chatter and press are never above medium on their own; registers and official feeds can be high.

## Limits
- Resolving words is a guess shown as a choice, never settled silently; the assistant asks which when more than one fits.
- Wikidata is volunteer-edited and can be wrong or out of date.
- Not run against the live sources before release: check the first few subjects by eye.
