# Post and records

Paper documents and emails come in, are read, and what's worth keeping is filed. The flow is the same whichever way a document
arrives. Only the first step differs:

1. **Arrive.** There are three ways in:
   - **email** forwarded to the shared address (checked against who may send, see [inbox.md](inbox.md));
   - **post scanned at the printer**;
   - **an email or file pasted or dropped** on the Inbox page.
2. **Read.** The text is taken from the document itself, with OCR for scans and photos.
3. **Understand.** What it is, who sent it, its date, and anything it asks of you (events, things to do, orders,
   decisions).
4. **Suggest.** Each suggestion appears under *To review*, on the Inbox page for email and the Scans page for post, including one to file the document.
5. **Confirm.** You accept, change or turn down each suggestion.
6. **Act and file.** Events go to calendars, things to do to Home and life, and the document to the archive.
7. **Review.** When a record's review date comes, you keep it, keep it longer, or destroy it.

## Scanning post

Scanned post and the archive are modules of their own (Modules page: *Scanned post* and *Archive*), each with a tab of
Home and life. Both need the Shared inbox module, which reads what they bring in.


With the scanner overlay (`docker-compose.scanner.yml`, offered by `scripts/setup.sh`), World Assistant appears on the
printer's own panel. It works with printers that offer *Computer (WSD)* scanning: Web Services for Devices, which most
network printers support.

To scan a document (a letter, certificate, form, receipt, anything on paper):

1. At the printer, choose **Scan**, then **Computer (WSD)**, then **World Assistant**.
2. Put one page on the glass at a time and press Start for each page.
3. Pages scanned within three minutes of each other make one document. *Finish now* on the Scans page puts them together
   straight away.

The Scans page (under Tasks) then shows the document with what it found. Under *Pages* you can:

- turn a page;
- (with Recipes from scans) take "World Assistant (recipe)" off the panel, or put it back: what is scanned to it goes straight to the
  Recipes page ([recipes.md](recipes.md));
- crop a page to the part you want (**Crop**, then drag over it): a recipe from a two-page spread, say. The cropped page keeps its scan's resolution;
- put the pages in another order;
- take a page out;
- split the document into two, or join it to another scanned one.

You can do this until anything from the document has been accepted. After each change it is read again.

A scanned document is kept until it's filed or you turn its *File* suggestion down, not for the inbox's usual time. The
paper may be gone by then. If a scanned document has waited more than a week to be filed, a reminder is sent twice a week.

### Setting it up

- **Give the printer a fixed address** on your router (a DHCP reservation), and enter it on the **Scans** page
  (**Settings**, then **Printer address**, then Save). The listener leaves the old printer's panel and joins the new one's within a few
  seconds: that is all a new printer needs. Only an address on your own network is taken (a private IPv4 address, or
  a name such as `epson.lan`). Setup asks for it too, as a starting point (the Scans page's choice wins), and for this
  server's address on your network.
- **To archive.** On the Scans page, under Scanner, tick **Archive** and choose a resolution (the list is what your printer
  says its scanner offers, 300 dpi up to 1200; **Check the printer's resolutions** asks it again). That name then appears on the printer's panel: use it
  for certificates, warranties, deeds and keepsakes. What is scanned to it is only filed: no events or things to do are
  taken from it, and its File card has **Keep for good** ticked. Its pages are archived at that resolution, as the
  scanner sent them (never compressed again), and read from a 300 dpi greyscale copy, which reads text best. An A4 page
  at 600 dpi is about four times the size of one at 300, and Paperless takes longer to read it.
- **How it works.** The listener (`scan-listener`) subscribes to the printer's scan events and names itself on the panel.
  The printer calls it back on port `WA_SCAN_PORT` (6390). The listener listens only to the printer's own address, holds
  no keys, and runs unprivileged with a read-only file system.
- **Options in `.env`:**
  - `WA_SCAN_NAME`: the name shown on the panel.
  - `WA_SCAN_DPI`: the resolution, 300 by default.
  - `WA_SCAN_FEEDER=true`: also offers a printer's document feeder.

If the Scans page says the scanner is *Not on the printer's panel yet*:

- check that the printer is on and on the network;
- in the printer's Web Config, check that WSD is switched on (Network Settings, then Services or Protocol).

## Filing

With the archive overlay (`docker-compose.paperless.yml`, offered by setup), every scanned document and every email worth keeping
gets a **File** suggestion beside its other suggestions. Before you press File, you can change:

- the title and kind (bill, statement, policy, medical and so on);
- who it's from, its date, and any reference;
- who it's for;
- its review date, or tick **Keep for good**, or put it **on hold** so it's never offered for destruction.

**What's suggested by itself:**
- all scanned post;
- bills, statements, payslips, tax, receipts, policies, vehicle, medical, certificates, pensions and appointments;
- school reports;
- anything with a deadline or a decision in it.

For any other email, the **File** button on it asks for a suggestion.

**What goes in the archive:**
- **A scanned document:** one PDF.
- **An email:** the email itself (`.eml`), plus each attachment as its own document. Logos are left out.
- **Pasted files:** each file as itself.

Filing happens within a minute or two of accepting. Paperless reads each document again (OCR, full-text search) and
keeps the original. The same file twice is filed once.

In Paperless, each document gets:
- its kind, sender and date;
- a tag for how it arrived (Post, Email, Pasted) and one for each person it's for;
- four fields: *Review on*, *Legal hold*, *Reference* and *World Assistant record*.

## Review dates

These are starting points that follow UK guidance (GOV.UK, HMRC). You can change any of them before filing, or later on
the record.

| Kind | Review |
|---|---|
| Statements, payslips and P60s, tax | Records behind a Self Assessment return: **22 months after the end of the tax year** (2025/26 until 31 January 2028). Self-employed or a landlord (a setting on the Archive tab): **five years after the 31 January deadline**. |
| Policies and contracts | 6 years |
| Vehicle (MOT, V5C, tax) | 3 years |
| Bills, receipts and invoices | 2 years |
| School, appointments, letters, other | 1 year |
| Medical, certificates and legal papers, pensions and mortgages | Kept for good |

**On the Archive tab (Home and life):**
- Records due for review are listed. For each: **Keep another year**, **Keep for good**, **Hold**, or **Destroy**.
- Destroying deletes the documents from the archive and its trash, and forgets the email or scan it came from. The
  record is kept, saying when it was destroyed and by whom.
- A record on hold can't be destroyed until it's released.
- On the first of each month, admins are told how many records are due.

## The archive (Paperless-ngx)

The overlay runs Paperless-ngx 3. It's on its own tailnet address, `https://paperless.<tailnet>`, with its own Tailscale
device, which needs an auth key on its first start.

- **Signing in:** as `admin`, with the password in the secrets folder (`paperless_admin_password.txt`). World Assistant
  uses the same account to file.
- **Other people:** sign in with Pocket ID (below), or add an account in Paperless for each person.

### Signing in with Pocket ID

With Pocket ID set up too (docs/pocket-id.md), people can sign in to the archive with their passkey.

1. **In Pocket ID** (its admin pages, *OIDC Clients*, **Add OIDC Client**): name it Paperless, with the callback URL
   `https://paperless.<tailnet>/accounts/oidc/pocketid/login/callback/`. Copy its client ID and secret. To say who may
   sign in, allow only a group there.
2. **Setup** (`scripts/setup.sh`): answer yes to "Sign in to the archive with Pocket ID?", and give the client ID and
   secret. They are kept in the secrets folder (`paperless_oidc.txt`), not in `.env`.
3. **In Paperless** (*Users & Groups*): make a group called **Household** and give it the permissions people need,
   view documents at least. A person's first sign-in makes their Paperless account, in that group. Until the group has
   permissions, they see nothing.

**The admin password keeps working.** World Assistant files with that account, and it is the way in if Pocket ID is
down.

**Why there is an `id-bridge` container.** Paperless has to call Pocket ID's address from its own container to finish
each sign-in, and containers do not see your tailnet. The bridge answers Pocket ID's address on the stack's internal
network, with the certificate Tailscale got for it, and passes each connection to Pocket ID (`app/tls_bridge.py`). That
certificate's key is readable by root only, so the bridge runs as root. It has no Linux capabilities, a read-only file
system, and only that certificate folder mounted, read-only. It reads the certificate again hourly, as Tailscale renews
it.
- **How it runs:** as an unprivileged user (10001) with no Linux capabilities.
- **Its helpers** (Tika and Gotenberg, which read emails and Office files; Valkey, its task queue) are on a network with
  no route out. Gotenberg's browser runs no scripts and loads nothing from the internet.

**Where things live:**
- **The database (SQLite):** `WA_PAPERLESS_DATA_DIR`, on a single pool's own path where there is one.
- **The documents:** `WA_PAPERLESS_MEDIA_DIR`, which setup asks for.

Back up both folders with your appdata. World Assistant's own backups only hold which documents were filed and when
they come up for review.

## Privacy

- **The model.** Scanned documents are read by the inbox's chosen model, the same as emails. With the bundled Ollama nothing leaves
  the house.
- **The archive** has no port on your network. It's reached over your tailnet or by World Assistant inside the stack.
- **Visibility.** Documents World Assistant files belong to the archive's admin account. Nobody else sees them in
  Paperless until you give them access there.

## The assistant

With the inbox shared with the assistant (Inbox page), `scanner_status`, `inbox_to_review`, `records_search` and
`records_due` answer over MCP and Siri ([assistant](assistant.md)). They read only, and give a document's details and
link, never what it says.

## API

| | |
|---|---|
| `POST /v1/scans/finish` | put the pages scanned so far together now |
| `POST /v1/scans/{id}/pages` | `{"order": [1, 0], "turn": {"1": 90}, "crop": {"0": [0.5, 0, 1, 1]}}`: pages in another order, turned, cropped (left, top, right, bottom as fractions of the turned page) or taken out |
| `POST /v1/scans/{id}/split` | `{"at": 2}`: two documents, the second from page 3 |
| `POST /v1/scans/{id}/join` | `{"other": id}`: the other document's pages added after this one's |
| `POST /v1/records/from-message/{id}` | a File suggestion for an email that didn't get one |
| `GET /v1/scans` | the scanner, and the scanned documents with their suggestions |
| `GET /v1/records` | records due for review, and the latest filed |
| `PUT /v1/records/settings` | `{"self_employed": true}` |
| `POST /v1/records/{id}/review` | `{"action": "keep" \| "extend" \| "hold" \| "release" \| "destroy", "until": "YYYY-MM-DD"}` |

A File suggestion is accepted like any other: `POST /v1/inbox/proposals/{id}/accept`, with `data` holding `title`,
`type`, `correspondent`, `date`, `reference`, `review_on`, `keep` and `hold`.
