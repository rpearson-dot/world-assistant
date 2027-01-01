# Shared inbox

One email address the household forwards things to: school letters, club and scout emails, orders and deliveries. World
Assistant reads each one and suggests what to do with it on the **Inbox** page (under Tasks):

- **events** (a trip, a non-uniform day, camp), sent as calendar invitations to the people they are for, so they land in
  each person's own calendar;
- **things to do** (return a form, pay, reply), which join Home and life and are reminded like any household job;
- **shopping** (things to buy or send in), added to the shopping list;
- **orders** (a supermarket collection, a delivery), one card each: see [A shop's order](#a-shops-order);
- **filing** (with the archive set up): the letter or email kept in Paperless-ngx with its details, until its review date.

Post scanned at the printer is read the same way. See [records.md](records.md) for scanning, filing and review dates.

Nothing is added until someone accepts it, unless a kind of sender is set to act by itself (below).

## Post, a recipe, or to archive

Each email, pasted email and scan is one of three things, which decides what happens to it:

| | What happens | Reviewed on |
|---|---|---|
| **Post** (the default) | Read for events, things to do and orders, and filing suggested | Inbox or Scans |
| **A recipe** | Handed to the Recipes page, never read as post ([recipes.md](recipes.md)) | Recipes |
| **To archive** (a certificate, a warranty) | Only filed: no events or things to do, and its File card keeps it for good | The File card |

Say which by email with a word of yours: the subject starting **Recipe:** or **Archive:** (**Keep:** and
**Certificate:** mean archive too), or the word alone on the first line of your note, or the shared address with
**+recipe** or **+archive** after its name (`home+archive@gmail.com`; Gmail delivers it to the same mailbox). A word in
what you forward never counts, so a newsletter titled "Recipe for success" stays post. On the printer, scan to
**World Assistant (recipe)** or **(archive)** ([records.md](records.md)). When pasting, choose **This is**. Change it
afterwards with **What is this?** on the item: post and archive are read again for it.

## Who can send to it

Only people allowed to. On the **People** page, each person's email addresses are listed: the one from their Pocket ID
account (once they have linked it) and any added there (a work address, or a child without a Pocket ID account). Tick
**May email Home and life** for whoever forwards mail.

An email is read only when it comes from one of those addresses **and** Gmail's own check says its signature passed (the
topmost `Authentication-Results` header, written by `mx.google.com`: DKIM or DMARC passed for the sender's domain). Anything
else is **set aside unread**: its sender, subject and date are shown on the Inbox page for 30 days, and admins get one
notification a day if any arrived. Allowing someone later applies to their next email.

Two more kinds of email from the household are read:

- **Forwarded automatically** by an iCloud Mail rule or a Gmail filter: Gmail's check shows the forwarder's own address
  (at iCloud, Gmail, Outlook, Yahoo or Proton) sent it on, and the original's signature passed too (or the forwarder's
  ARC seal did). It counts as from the forwarder. A forwarding rule on your own domain isn't enough: set aside.
- **Apple Calendar invitations** that add the shared address as a guest, signed by Apple, whose organiser is one of
  the household. They are **noted**, not offered as events, since the event is already in that person's calendar; tick
  **Offer Apple Calendar invitations from the household as events** to be offered them.

**Read it** on an email set aside fetches it from the mailbox again and reads it: you vouch for it, as if you had
pasted it, and it counts as yours. Nothing is sent to its sender. **Read it** and **Remove** both take it off the list at
once. An Apple invitation that is set aside says who organised it: if that is one of you, add that address on the People page.

An address two people share (one has it in Pocket ID, another added it) belongs to neither until it is fixed; the People
page shows the clash. If Pocket ID lets people edit their own details, turn that off, so nobody can put someone else's
address on their account.

## Setting it up

1. **The mailbox.** Gmail: turn on 2-Step Verification for the shared account, then create an app password at
   <https://myaccount.google.com/apppasswords>. In the Inbox's settings (the link at the foot of the page), enter the shared address and the app
   password, tick **Collect every 15 minutes** and Save, then **Test signing in**. The same password reads the mailbox and
   sends invitations: no Google Cloud project is needed. Other providers work too (set their IMAP and SMTP servers).
2. **People.** On the People page, add addresses and tick **May email Home and life**.
3. **Invitations.** Each person allows invitations from the shared address in Google Calendar (Settings, Events from
   Gmail / "Add invitations to my calendar") or adds it to their contacts. Choose who is invited when an email names
   nobody, and whether the shared address is invited too (its own calendar).
4. **Optional: the shared calendar on the page.** Google Calendar, the shared calendar's settings, Integrate calendar,
   "Secret address in iCal format": paste it in the settings. It is only read.
5. **Optional: a model** (below). If setup added the bundled Ollama, it is already chosen.
6. **Optional: automatic forwarding.** In each person's own Gmail, a filter that forwards mail from the school or Online
   Scout Manager means nothing is forgotten.

## Pasting or dropping an email

No mailbox yet, or an email that never reached the shared address? At the top of the Inbox page, **Paste or drop an
email**:

- **Paste** an email (or a letter's text) copied from your mail app. Copied with its From, Sent and Subject lines, or as
  Outlook on the web and Gmail copy it (the subject, then the sender, "on behalf of" included), it knows who sent it and
  when, which sorts it and dates its "next Friday".
- **Drag and drop**, or choose, saved emails (`.eml`: Apple Mail and Thunderbird drag them out as `.eml`; Outlook on the web
  downloads them). Each is read as its own email, attachments and all.
- **Drop files**, such as a letter's PDF, a photo of one, or a Word or Excel file. They are read together as one email, with
  any text pasted alongside. Up to 10 files and 30 MB.
- Outlook's `.msg` files can't be read yet: save the message as `.eml`, or paste its text.

Press **Process**. It is read exactly like a forwarded email. The person pasting vouches for it, so no signature is
checked; it is listed as "pasted by" them.

## Your choice: optional requests

Fundraising, volunteering, clubs and "if you'd like to" emails ask the household to choose, not to do something. They
appear as one **Your choice** card, not a list of tasks:

- the question, a link to the form to answer on, and the reply-by date if there is one (until then it is on Home and life
  as "Decide: …");
- each separate thing you could agree to, with roughly when (for example, "boards displayed early 2027" and "a second
  campaign in July");
- **We're taking part:** tick what you signed up for. Each ticked thing with a date becomes a reminder on Home and life
  for that time, and nothing else is added. **Not for us** files it.
- When a later email asks about the same thing, the card says what you decided before.

Shortened links (bit.ly and similar) are never opened by World Assistant, because where they go can't be seen without
opening them. Rough dates ("early 2027", "in July", "late March") are read as the first day they could mean.

A thing to do with no date is due a week after it is accepted, not the same day. An email with nothing to do says so.

## A shop's order

A confirmation, a change or a receipt from a shop or courier becomes one card for the order, not a list of jobs:

- **what was substituted** for what, and **what is not coming** (ticked items can go back on the shopping list);
- **the collection or delivery slot**, with **Add to the calendar**, which sends an invitation to the people ticked (or
  to whoever gets invitations by default).

A later email with the same order number updates the card. If the slot changed, it offers to move the calendar entry;
if the order was cancelled, to take it out. When there is nothing swapped, nothing missing and no slot to come, the
email is only marked as read. An order always asks, even when shops are set to act by themselves.

The wording is read by rules. The model is asked only when an email mentions a substitution or slot that the rules could
not read, and its answer is used only where the email has the same words. If that fails too, the card says to check the email.

## Each email: Process, Add all, Ignore all, Remove

- **Process** reads it again (after you change the model, names or sites); suggestions not yet decided are replaced.
- **Add all** accepts every suggestion still waiting, as suggested: events are sent as invitations, things to do join Home
  and life, shopping goes on the list.
- **Ignore all** sets aside every suggestion still waiting from it.
- **File** (with the archive set up) asks for a filing suggestion for an email that didn't get one by itself.
- **Pages** (scanned post) turns, reorders, takes out, splits or joins pages.
- **Remove** forgets the email and its undecided suggestions. Anything already added from it stays (the event in people's
  calendars, the job on Home and life). Set-aside emails can be removed too.

## How an email is read

- **The forward is unwrapped.** Forwarded as an attachment, or inline from Gmail, Apple Mail, Outlook or Yahoo; a forward
  of a forward is unwrapped to the innermost. The original sender, date and subject are used, and dates like "next Friday"
  are read from the date the original was sent. What the forwarder typed above it is shown as their note.
- **The sender is sorted**: school (the school's own `.sch.uk` domain, Arbor, ParentPay, ParentMail, Weduc, Bromcom and
  others), clubs and activities (Online Scout Manager, Girlguiding, Spond and others), shopping and deliveries, or unsorted.
  Choosing a kind on an email makes a rule for that sender's domain.
- **Attachments are read**: PDFs page by page (scanned pages through Tesseract OCR, up to 20 an email), Word and Excel
  files, photos of letters, and calendar files (their events are used as they are).
- **Links are read only when it is safe.** A link that looks like an action (pay, reply, confirm, unsubscribe, sign in) or
  goes to a portal that needs a sign-in (ParentPay, Arbor, Online Scout Manager, Google Forms) is never opened: it is shown
  for you to tap, and payment and form links become things to do. Pages and PDFs on the sender's own website or a site on
  your list are read (public addresses only, robots.txt obeyed, at most five an email). Everything else is listed.
- **The text is read** by the model you choose, or, without one, by rules: a line with a date is an event, or a thing to do
  when it asks for something by that date.
- **Names mean people.** In the settings, "Names" maps words to people: a child's name, their class, year group or scout
  section. An event or thing to do that mentions one is for that person.
- A later email that moves an accepted event's date is shown as a **change of date**; accepting it updates the same event
  in everyone's calendar. **Take back** on an accepted event cancels its invitation.

Each sender gets a notification on their own topic when their email arrives ("Got it") and when it has been read ("2
things to review"). On Sundays each person gets their week ahead.

## Hard to read, and reading pictures

Every page read by OCR is measured. This covers a scanned page, a photo, a picture attached to an email, and a PDF page
that is mostly pictures. Tesseract scores each word from 0 to 100, and a page is marked **hard to read** when:

- its words average below 70;
- more than a quarter of its words score below 60;
- it gave next to no words (fewer than 12); or
- it is a PDF page with its own text that is mostly pictures (45% or more of the page), as a flyer or poster is. Its
  pictures' words are read by OCR and added, but what they show isn't.

A scanned page is a picture by nature, so it's judged by how well its words read.

**Where it shows:**
- A message with a hard page carries a *hard to read* badge.
- The message lists each hard page and why. **Show where** draws the page with the doubtful lines outlined, or with a
  dashed border when it is mostly pictures.
- Every suggestion from such a message says so, to be checked against the original.

**Reading pictures** (in the settings). A vision model can look at the hard pages, and only those, and write out what they say,
including the words in pictures and tables. Its text replaces Tesseract's for that page; Tesseract's is kept. The
message is then read as usual. The choices are:

| | |
|---|---|
| **The bundled one** (the default) | the bundled Ollama's vision model, if one is chosen (below) |
| **Off** | hard pages are only marked |
| **Ollama** | yours, or the bundled one with another model |
| **An OpenAI-compatible server** | |
| **Claude (Anthropic API)** | pages are sent out of the house: it asks for your consent first, like the text model |

**Running it locally:**
- Choose a vision model for the bundled Ollama under *The bundled Ollama's models* (below). **granite3.2-vision:2b** (Apache 2.0, about 2.4 GB) is made for
  documents. **qwen2.5vl:7b** (Apache 2.0, about 6 GB) reads more, more slowly.
- It is downloaded and checked like the text model.
- Without a graphics card a page takes a minute or more. So hard pages wait (*its hard pages are with …*) and a worker
  job sends them one message at a time, at most four pages a message (a setting).
- **Read the pictures** on a message sends its hard pages again, after choosing a model, say.

## How it was read, and trying other models

**Show what was read** on a message ends with **How it was read**, one line a step:

- **Getting the text:** for each attachment, its own text (a PDF, Word or Excel file) or Tesseract OCR, with its word
  count, average confidence and any hard pages.
- **Reading pictures:** which vision model read which page and why, or that none was needed.
- **Reading it:** which model read it (or the rules), how long it took, and how many of its answers were dropped as not
  fitting.

Each step has 👍 and 👎 and a note. **How each method has been rated** totals them by method and model, so you can see
which do well over time.

**Read it again with another model…** picks any model the Ollama in use has, for the text and, if you like, for the
pictures first (only the hard pages, or every page). It waits its turn like any other: on a CPU a page can take minutes.
What it found before is kept under **Earlier readings** to compare, and its undecided suggestions are replaced.
**Process** does the same with the models chosen in the settings. To try a model Ollama does not have yet, choose it
in the settings first, which downloads it.

A scan is given to the model as a scanned document (a letter, certificate, form, receipt or anything else on paper;
never as an email), all of it, without the scanner's own note. The
names and roles printed under signatures become **Signed by**; a signature itself, read as stray letters, is ignored.
Answers such as "Not specified" or "N/A" are treated as blank.

## The model

Choose one in the settings, **Reading the text**:

| Choice | What it is | Email text leaves the house? |
|---|---|---|
| No model | Rules, calendar files and document text only | No |
| Ollama | An Ollama server you already run (give its address), or the bundled one | No |
| OpenAI-compatible | LM Studio, vLLM, llama.cpp's server, LocalAI, or OpenAI itself (address, model, optional key) | Only if the server is outside the house |
| Claude (Anthropic API) | Your Anthropic API key; the default model is quick and cheap | Yes |

A model outside the house is only used once **I accept that email text is sent to it** is ticked. **Try it on a made-up
letter** checks it answers in the right shape. Whatever the model says only ever becomes a proposal; it has no tools, and
it is told the email is data, not instructions.

### The bundled Ollama (CPU only)

For a server with no model of its own. `scripts/setup.sh` asks "Add Ollama?"; it starts with phi4-mini, downloaded and
checked by itself, and the Inbox page uses it unless you choose another.

**Choosing its models** (the Inbox's settings, *The bundled Ollama's models*): give the text model and, if you want one,
a vision model, then **Download and check**. World Assistant cannot reach Docker, so the updater container does it
within a minute (`scripts/model-runner.py`, log in `model-runner.log` in the data folder):

- it writes the names to `.env`;
- it runs the steps below (download through the proxy, then the check);
- it starts Ollama again.

The page shows how it is going. On success the new models are in use; if the check fails, nothing in use changes.

**Where the model comes from.** Either source works:

| Source | Name | Notes |
|---|---|---|
| Ollama's library | `phi4-mini` (the default, MIT licence, about 2.5 GB), `qwen2.5:7b`, … | Simplest. Check each model's licence on its page: some, such as `qwen2.5:3b`, allow research and non-commercial use only. |
| Hugging Face | `hf.co/<owner>/<repo>:<quantisation>`, e.g. `hf.co/microsoft/…-GGUF:Q4_K_M` | Prefer the model maker's own repository, or a well-known packager. Hugging Face scans its files too. |

**How it is fetched and checked**, before Ollama may start:

1. `model-proxy` is the only way out: an HTTPS proxy that lets through just Ollama's library (and its file host) and
   Hugging Face (and its file hosts), and refuses everything else. It stops by itself after ten idle minutes.
2. `ollama-pull` downloads the model through it, **only if it is not there yet**: starting again never changes the
   model by itself. To fetch it again on purpose (a newer version), run
   `WA_OLLAMA_REFRESH=1 docker compose up -d ollama-pull` and then `docker compose up -d`.
3. `model-check`, with no network at all, checks every part of the download against the digest its source published,
   then reads the GGUF file's header, metadata, tensor table and chat templates with strict limits, without loading the
   model (`app/modules/inbox/modelcheck.py`). It looks for the kinds of malformed file that have broken model readers
   before, and for template-injection patterns. A problem stops here: Ollama does not start, and `docker compose logs
   model-check` says why.
4. `ollama` then starts, with no port and no route out (an internal network shared only with World Assistant).

**The fingerprint.** The Inbox page shows the model's name, size and fingerprint (its digest), and since when.
World Assistant checks it daily and before reading any email; if the same model's fingerprint ever changes, every
admin is told. It should only change when someone fetches it again on purpose.

Ollama is capped at 6 CPUs and 6 GB (`WA_OLLAMA_CPUS`, `WA_OLLAMA_MEMORY`) and unloads the model five minutes after
the last email. On a 6-core desktop CPU, expect about a minute per part of an email with a 3–4B model, two or three with
a 7–8B one; emails wait in a queue and are read one at a time in the background. Long newsletters send only the parts
that mention a date, money, something to bring, a deadline or one of your names.

## Acting by itself

In the settings, **Acting by itself**: for the kinds of sender ticked, events and things to do are accepted without asking
(invitations sent, jobs added). Shopping always asks. Start with none, and tick a kind once its suggestions have been right
for a while.

## Privacy

- The mailbox is opened read-only: nothing is marked read, moved or deleted.
- Emails, their attachments and the pages read from links are kept for 30 days (a setting), then forgotten; what was found
  and decided is kept. Set-aside emails keep only sender, subject and date, for 30 days.
- The app password, the calendar's private address and any model key are kept with World Assistant's other keys.
- The assistant (MCP and Siri) can read what the inbox added only if **Let the assistant read what the inbox added** is
  ticked, and never the emails.
- Invitations are only ever sent to addresses on the People page (and the shared address), and each is logged.

## API

`GET /v1/inbox`, `GET /v1/inbox/messages/{id}` (and `/attachments/{n}`), `POST /v1/inbox/messages/{id}/label`,
`/again`, `/retry` and `/rate`, `GET /v1/inbox/installed` and `/ratings`, `POST /v1/inbox/proposals/{id}/accept`, `/ignore` and `/cancel`, `GET /v1/inbox/calendar`,
`GET/PUT /v1/inbox/settings`, `POST /v1/inbox/test`, `/model/test` and `/collect`, `GET /v1/inbox/rules`. People:
`POST /v1/people/{id}/emails`, `DELETE /v1/people/{id}/emails/{address}`, and `may_email_household` on `PATCH /v1/people/{id}`.
Jobs: `inbox_collect` (every 15 minutes), `inbox_read` (every 5 minutes), `inbox_daily` (07:53).
