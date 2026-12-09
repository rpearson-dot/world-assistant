# Tell me about (`subject`)

A self-contained module. On the graph page, a "Tell me about" row takes some words, offers typed candidates to pick from, and draws the choice as a new subject node with its findings around it. The existing graph is cleared for it; only things directly related (a company's linked places and changes) are brought in. Also `GET /v1/subject/resolve?q=` and `GET /v1/subject/graph?id=`, and the assistant tool `tell_me_about`.

A finding that lists things ("Registered leases here", "Company-owned land nearby") has each of them as its own node joined to it (`LISTS`), up to 8 each: every lease, every title. They wait until you select the heading: its details then offer **Show the N listed**, which brings them out around it, each one to select. Two leases at one address stay two nodes; only the very same item said twice (in different capitals, say) is one.

**Following a connection.** A node that is a subject itself (a business near the place, a company that owns land there or has changed lately) is told about when you select it: what is known about it joins that node on the graph, as if you had asked "Tell me about" it. A business is looked up from its name and postcode (`biz:LAT,LON:Name|PC`, the same lookup as the Here page). What you asked about is step 0; its direct connections are gathered in the background as soon as they appear (two at a time, at most 12), so they open at once; their own connections (step 2) are gathered when you select them. Nothing further out is looked into: selecting one offers **Tell me about this instead**, which starts afresh from it.

**Offices.** For an office or position ("Prime Minister of the United Kingdom"), the answer starts with who holds it now and who held it before, from Wikidata's office-holder statements (the current one has no end date; Wikidata's preferred statement wins), marked "as recorded on Wikidata" since it is only as current as Wikidata. Every fact that names another item (a person, a place, an organisation) can be selected and followed.

**Who runs it.** The same "current first" rule covers every role Wikidata records: a company's chief executive, chair, director or manager and board members, a place's head of government and head of state, and a person's positions: those still in post first, then the one before. An organisation on Wikidata with a Companies House number (P2622) also gets the register's current directors and officers and its people with significant control, and the number as a connection to follow. Directors, officers and people with significant control are one list, each person once, with what they hold, how they control it and the correspondence address the register gives (never a home address or birth date, which the register does not publish); a person named in both parts is trusted a level more. Selecting a director or officer opens the companies the register says they serve or served (current first), each a company to open in turn: reached only from a company's list, by the register's own id, never by searching a name, and nothing else (no press, no social media, no other source) is looked up about them. The registered office is shown, and what is around it is joined to the company by a line reading "near its registered office".

**The same thing once.** Findings that say the same thing are one node: the same link however it is spelled (http or https, www., a trailing slash, a `#` part or tracking tags), the same words, one source pointing at the same page twice (a menu linked from every page), or two sources' location of a branch within 150 m with a word of the name in common. When different sources agree, the node says so ("confirmed by: website, openstreetmap"), its confidence goes up a level, and the summary counts how many were confirmed by more than one source.

## What it can be about
- **A place** (a saved place or an OpenStreetMap result): who is behind it and what constrains it (Who is behind a place), social chatter, and the official signals around it (bus disruptions, roads, floods, power, events, storm overflows, air quality).
- **An organisation**: a company (Companies House) or charity (Charity Commission): register card, control, charges, changes, and chatter near its registered office.
- **A public figure, organisation or place on Wikidata**: allowlisted Wikidata properties (occupation, positions held, party, employer, notable work, founded, headquarters, owner...) and the first two sentences of the English Wikipedia summary, with credit and a link.

**Books, films, TV, music and games.** A person's or company's works come only from a record that ties them to it,
never from a name that matches: a Wikidata statement naming them on the work (they wrote, directed, produced, designed,
developed, published, released, performed in or composed it, or it is about them), or the works listed under the id
Wikidata gives for them on Open Library (books), TMDB (films and TV) or MusicBrainz (albums and EPs), with a link to their
IMDb page from their IMDb id (IMDb itself is not read: its terms forbid it). Each work can be followed: a book
(type an ISBN, or a title to choose from) shows its edition, first publication, authors and subjects; a film or TV
series (TMDB) its year, summary, companies, director, writers and cast; a game or any other work on Wikidata its
developer, publisher, designers, platforms, series and what it is based on. A credit (an author, a director, a cast
member) is followed on to that person only when it carries their Wikidata id. TMDB needs a free non-commercial key in
Settings; this product uses the TMDB API but is not endorsed or certified by TMDB. Open Library (CC0 data) and
MusicBrainz need none.

**Companies: listed, where, and their group.** For a company (from Companies House, Wikidata or its LEI), found by
identity, never by name:

- **Where its shares trade**, from its own Wikidata item (the subject itself, or the item recorded with its Companies
  House number or LEI): each stock exchange with its ticker, current listings first and former ones with the date they
  ended, and its ISIN.
- **A delayed share price** for up to two current listings, with a price key in Settings: **Alpha Vantage** (free key,
  25 requests a day, covers the London Stock Exchange) or **Twelve Data** (a free key covers US exchanges only). A quote
  is kept 15 minutes. London prices are quoted in pence and shown in pounds. Delayed, and never advice.
- **Property it owns**: the land and buildings registered to its company number in HM Land Registry's
  company-ownership file (CCOD, loaded on the Modules page), with the count and the first 15 by address. Matched by
  number only; a body that holds land through another name or a subsidiary shows none.
- **Its LEI and group**, from GLEIF's Legal Entity Identifier register (no key, CC0): the LEI and whether it is kept up
  to date, the direct and ultimate parent it reports, and its subsidiaries, each a subject to follow (a UK company opens
  its Companies House entry, one abroad its LEI). An LEI typed in (`lei:` subjects) is that entity.

**Is it the official site?** Every website starts with a verdict, **Official**, **Probably genuine**, **Not confirmed**
or **Caution**, with each check under it:

- **For it:** named as an organisation's official website on Wikidata (official, unless something counts heavily
  against it); registered to an organisation, more so one on the Companies House register; a certificate that names a
  verified organisation (organisation or extended validation), more so when the name matches; a logo in inboxes backed
  by a mark certificate (BIMI with a VMC or CMC); registered or first saved by the Internet Archive five or more years ago.
- **Against it:** registered under a year ago (more so under six months or a month); a certificate that is not trusted;
  looking like an official website seen here before (the same name under another ending, lookalike letters such as
  `examp1e` or `rn` for `m`, one letter changed, or the name with words added); calling itself an organisation whose
  official website is elsewhere; listed on the Spamhaus Domain Block List.
- **Caution whatever else:** listed by Spamhaus for phishing, malware or botnet control, or on OpenPhish's list of
  phishing sites.

Email protection does not count: a copycat domain can have DKIM, SPF and DMARC too. Spamhaus does not answer public DNS
resolvers (Google, Cloudflare): the server's own resolver must ask it, or the check says it could not be made.

**Check an email.** Did a message really come from who it says? Paste it whole (Gmail: Show original; Outlook: View
source) on **Check an email** beside Tell me about (`/subject/email`), `POST /v1/subject/email-check`, or the
`check_email` tool. Its DKIM signatures are verified here against the sender's DNS (a signature from the same
organisation's domain that verifies shows it came from there and was not changed); without the body, the reader's own
mail provider's DKIM, SPF and DMARC results (its Authentication-Results header) are used. It warns when replies go
elsewhere or the sender's name shows a different address, and links to Tell me about the sender's domain. The message
is read, not kept.

**Websites.** A website is a subject of its own: type a domain or a web address (`example.co.uk`,
`https://www.example.co.uk/menu`), or follow an organisation's website (its official website on Wikidata). After the
verdict above, it shows:

- **Registration** from the registry's own record (RDAP, which replaced WHOIS; Nominet for .uk, found through IANA's
  list for the rest): registered, expires, last changed, the registrar, and the registrant when it is an organisation,
  with its address, linked to the Companies House entry with exactly that name. A registrant who may be a private person
  is shown as that and nothing is kept, unless the website is their business (it describes itself as one, sells through a
  shop platform or takes bookings or payments): then a sole trader's name and published address are kept like an
  organisation's, because they link their business's sites.
- **Email**, read from its own DNS: who handles it (Microsoft 365, Google Workspace and so on), and **how well it is
  protected from forgery**, graded good, fair or poor: DMARC (policy, coverage, reports), SPF (missing, `+all`, too many
  lookups, deprecated `ptr`), DKIM (keys on the usual selector names), MTA-STS, TLS reporting, BIMI and DNSSEC, each with
  what is wrong. The services that send its email (Mailchimp, SendGrid…) from its SPF record.
- **DNS and hosting**: who runs its DNS, the reverse name of its web server, the CA allowed to issue its certificates, and
  the services it has verified in DNS (Google, Microsoft 365, Meta, Apple, Atlassian, Stripe…).
- **Its home page** (one page, robots.txt obeyed): title, what it is built with (WordPress, Shopify, Wix…), the analytics,
  chat and booking services it loads, its analytics and tag ids, and the social profiles it names.
- **Other websites tied to it**: the same organisation (or trading) registrant, the same registrant address, or the same
  Google Analytics, Tag Manager, Ads, AdSense or Meta Pixel id, among the websites looked at before (kept in `web_fact`).
  An agency can set up many owners' sites, so these are rated low to medium.

Nothing is scanned or probed beyond what a visitor or a mail server asks: one TLS handshake for its certificate (to a
public address only), no port scans and no list of subdomains.

**Summary report.** Any subject's answer as a report to read, print, save as a PDF or copy as text: the summary, then
what was found grouped by source with confidence and links, what could not be read, and the sources. On the graph,
**Summary report** in a subject's details; `GET /v1/subject/report?id=`; and `tell_me_about` with `report=true`.

**Members of Parliament.** A Member of either House whose Wikidata item gives their parliament.uk member ID (P10428) also gets their public role from UK Parliament's Members API (Open Parliament Licence): their seat ("Member of Parliament for …", since when) or the Lords, their party, the government, opposition and other posts they hold now, and their current committees, linked to their page on members.parliament.uk. Parliament is asked only by that id, never by a person's name; contact details, addresses and the register of interests are not read. Wikidata's own positions also say the constituency. A name with a title or letters after it ("Antonia Bance MP", "Sir …") is searched for without them as well.

**Chains and a company's own pages.** For an organisation, "Tell me about" shows what it is on Wikidata ("restaurant chain") and then asks three sources about its locations, each as its own finding so they can be compared:
1. **Wikipedia's infobox**: the number of locations the article gives, with its year, when it starts with a number.
2. **The company's own website**: the address Wikidata gives for its official site. Its home page is read and, if the home page lists no branches and links a page of locations, that page too (two pages at most). Branches are read only from the page's structured data (schema.org); nothing is guessed from wording, and a site with no such list says so. Each branch with a position opens in Here. Any link to a **menu or a list of services** is kept as a finding with its link.
3. **OpenStreetMap**: places with exactly that name. This is what the map holds, not a count of branches, so it is the fallback.

If nothing matches the words typed, they are retried without a trailing word such as "restaurant" or "pub".

Reading a website is limited: only the official website Wikidata names (never an address typed in), only public addresses (a name that resolves to a private one, and a redirect into one, are refused), http and https on the usual ports, at most two pages of 1 MB, HTML only, and the site's robots.txt is obeyed (if it cannot be read, the site is not read). Nothing on a page is acted on. The answer is kept for a week. A site that changes its address between the check and the connection could slip past the address check; the risk is accepted for a public site Wikidata names.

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
