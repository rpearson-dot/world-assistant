# Post and records

Letters and emails come in, are read, and what's worth keeping is filed. The flow is the same whichever way a document
arrives. Only the first step differs:

1. **Arrive.** There are three ways in:
   - **email** forwarded to the shared address (checked against who may send, see [inbox.md](inbox.md));
   - **post scanned at the printer**;
   - **an email or file pasted or dropped** on the Inbox page.
2. **Read.** The text is taken from the document itself, with OCR for scans and photos.
3. **Understand.** What it is, who sent it, its date, and anything it asks of you (events, things to do, orders,
   decisions).
4. **Suggest.** Each suggestion appears under *To review* on the Inbox page, including one to file the document.
5. **Confirm.** You accept, change or turn down each suggestion.
6. **Act and file.** Events go to calendars, things to do to Home and life, and the document to the archive.
7. **Review.** When a record's review date comes, you keep it, keep it longer, or destroy it.

## Scanning post

With the scanner overlay (`docker-compose.scanner.yml`, offered by `scripts/setup.sh`), World Assistant appears on the
printer's own panel. It works with printers that offer *Computer (WSD)* scanning: Web Services for Devices, which most
network printers support.

To scan a letter:

1. At the printer, choose **Scan**, then **Computer (WSD)**, then **World Assistant**.
2. Put one page on the glass at a time and press Start for each page.
3. Pages scanned within three minutes of each other make one letter. *Finish now* on the Inbox page puts them together
   straight away.

The Inbox page then shows the letter with what it found. Under *Pages* you can:

- turn a page;
- put the pages in another order;
- take a page out;
- split the letter into two, or join it to another scanned letter.

You can do this until anything from the letter has been accepted. After each change the letter is read again.

A scanned letter is kept until it's filed or you turn its *File* suggestion down, not for the inbox's usual time. The
paper may be gone by then. If a scanned letter has waited more than a week to be filed, a reminder is sent twice a week.

### Setting it up

- **Give the printer a fixed address** on your router (a DHCP reservation). Setup asks for that address and for this
  server's address on your network.
- **How it works.** The listener (`scan-listener`) subscribes to the printer's scan events and names itself on the panel.
  The printer calls it back on port `WA_SCAN_PORT` (6390). The listener listens only to the printer's own address, holds
  no keys, and runs unprivileged with a read-only file system.
- **Options in `.env`:**
  - `WA_SCAN_NAME`: the name shown on the panel.
  - `WA_SCAN_DPI`: the resolution, 300 by default.
  - `WA_SCAN_FEEDER=true`: also offers a printer's document feeder.

If the Inbox page says the scanner is *Not on the printer's panel yet*:

- check that the printer is on and on the network;
- in the printer's Web Config, check that WSD is switched on (Network Settings, then Services or Protocol).

## Filing

With the archive overlay (`docker-compose.paperless.yml`, offered by setup), every letter and every email worth keeping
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
- **A scanned letter:** one PDF.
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
| Statements, payslips and P60s, tax | Records behind a Self Assessment return: **22 months after the end of the tax year** (2025/26 until 31 January 2028). Self-employed or a landlord (a setting on the Inbox page): **five years after the 31 January deadline**. |
| Policies and contracts | 6 years |
| Vehicle (MOT, V5C, tax) | 3 years |
| Bills, receipts and invoices | 2 years |
| School, appointments, letters, other | 1 year |
| Medical, certificates and legal papers, pensions and mortgages | Kept for good |

**Under Records on the Inbox page:**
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
- **Other people:** add an account in Paperless for each person who should browse the archive.
- **How it runs:** as an unprivileged user (10001) with no Linux capabilities.
- **Its helpers** (Tika and Gotenberg, which read emails and Office files; Valkey, its task queue) are on a network with
  no route out. Gotenberg's browser runs no scripts and loads nothing from the internet.

**Where things live:**
- **The database (SQLite):** `WA_PAPERLESS_DATA_DIR`, on a single pool's own path where there is one.
- **The documents:** `WA_PAPERLESS_MEDIA_DIR`, which setup asks for.

Back up both folders with your appdata. World Assistant's own backups only hold which documents were filed and when
they come up for review.

## Privacy

- **The model.** Letters are read by the inbox's chosen model, the same as emails. With the bundled Ollama nothing leaves
  the house.
- **The archive** has no port on your network. It's reached over your tailnet or by World Assistant inside the stack.
- **Visibility.** Documents World Assistant files belong to the archive's admin account. Nobody else sees them in
  Paperless until you give them access there.

## API

| | |
|---|---|
| `POST /v1/inbox/scans/finish` | put the pages scanned so far together now |
| `POST /v1/inbox/messages/{id}/pages` | `{"order": [1, 0], "turn": {"1": 90}}`: pages in another order, turned, or taken out |
| `POST /v1/inbox/messages/{id}/split` | `{"at": 2}`: two letters, the second from page 3 |
| `POST /v1/inbox/messages/{id}/join` | `{"other": id}`: the other letter's pages added after this one's |
| `POST /v1/inbox/messages/{id}/file` | a File suggestion for an email that didn't get one |
| `GET /v1/inbox/records` | records due for review, and the latest filed |
| `POST /v1/inbox/records/{id}/review` | `{"action": "keep" \| "extend" \| "hold" \| "release" \| "destroy", "until": "YYYY-MM-DD"}` |

A File suggestion is accepted like any other: `POST /v1/inbox/proposals/{id}/accept`, with `data` holding `title`,
`type`, `correspondent`, `date`, `reference`, `review_on`, `keep` and `hold`.
