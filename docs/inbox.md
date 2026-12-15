# Shared inbox (Home and life)

One email address the household forwards things to: school letters, club and scout emails, orders and deliveries. World
Assistant reads each one and suggests what to do with it on the **Inbox** page (a tab of Home and life):

- **events** (a trip, a non-uniform day, camp), sent as calendar invitations to the people they are for, so they land in
  each person's own calendar;
- **things to do** (return a form, pay, reply), which join Home and life and are reminded like any household job;
- **shopping** (things to buy or send in), added to the shopping list.

Nothing is added until someone accepts it, unless a kind of sender is set to act by itself (below).

## Who can send to it

Only people allowed to. On the **People** page, each person's email addresses are listed: the one from their Pocket ID
account (once they have linked it) and any added there (a work address, or a child without a Pocket ID account). Tick
**May email Home and life** for whoever forwards mail.

An email is read only when it comes from one of those addresses **and** Gmail's own check says its signature passed (the
topmost `Authentication-Results` header, written by `mx.google.com`: DKIM or DMARC passed for the sender's domain). Anything
else is **set aside unread**: its sender, subject and date are shown on the Inbox page for 30 days, and admins get one
notification a day if any arrived. Allowing someone later applies to their next email.

An address two people share (one has it in Pocket ID, another added it) belongs to neither until it is fixed; the People
page shows the clash. If Pocket ID lets people edit their own details, turn that off, so nobody can put someone else's
address on their account.

## Setting it up

1. **The mailbox.** Gmail: turn on 2-Step Verification for the shared account, then create an app password at
   <https://myaccount.google.com/apppasswords>. On the Inbox page, under Set up, enter the shared address and the app
   password, tick **Collect every 15 minutes** and Save, then **Test signing in**. The same password reads the mailbox and
   sends invitations: no Google Cloud project is needed. Other providers work too (set their IMAP and SMTP servers).
2. **People.** On the People page, add addresses and tick **May email Home and life**.
3. **Invitations.** Each person allows invitations from the shared address in Google Calendar (Settings, Events from
   Gmail / "Add invitations to my calendar") or adds it to their contacts. Choose who is invited when an email names
   nobody, and whether the shared address is invited too (its own calendar).
4. **Optional: the shared calendar on the page.** Google Calendar, the shared calendar's settings, Integrate calendar,
   "Secret address in iCal format": paste it under Set up. It is only read.
5. **Optional: a model** (below). If setup added the bundled Ollama, it is already chosen.
6. **Optional: automatic forwarding.** In each person's own Gmail, a filter that forwards mail from the school or Online
   Scout Manager means nothing is forgotten.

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
- **Names mean people.** Under Set up, "Names" maps words to people: a child's name, their class, year group or scout
  section. An event or thing to do that mentions one is for that person.
- A later email that moves an accepted event's date is shown as a **change of date**; accepting it updates the same event
  in everyone's calendar. **Take back** on an accepted event cancels its invitation.

Each sender gets a notification on their own topic when their email arrives ("Got it") and when it has been read ("2
things to review"). On Sundays each person gets their week ahead.

## The model

Choose one under Set up, **Reading the text**:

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

For a server with no model of its own. `scripts/setup.sh` asks "Add Ollama?" and which model (qwen2.5:3b by default,
about 2 GB; qwen2.5:7b reads messy letters better but is slower). On `docker compose up` the model downloads by itself,
and the Inbox page uses it unless you choose another. To change the model later, run setup again.

Ollama has no port and no route out: it is on an internal network shared only with World Assistant. The download runs in
a separate, short-lived container (`ollama-pull`) that stops when it is done; on later starts it only checks the model is
current, and an existing model is enough when offline. Ollama is capped at 6 CPUs and 6 GB (`WA_OLLAMA_CPUS`,
`WA_OLLAMA_MEMORY`) and unloads the model five minutes after the last email. On a 6-core desktop CPU, expect about a
minute per part of an email with a 3–4B model, two or three with a 7–8B one; emails wait in a queue and are read one at a
time in the background. Long newsletters send only the parts that mention a date, money, something to bring, a deadline
or one of your names.

## Acting by itself

Under Set up, **Acting by itself**: for the kinds of sender ticked, events and things to do are accepted without asking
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

`GET /v1/inbox`, `GET /v1/inbox/messages/{id}` (and `/attachments/{n}`), `POST /v1/inbox/messages/{id}/label` and
`/again`, `POST /v1/inbox/proposals/{id}/accept`, `/ignore` and `/cancel`, `GET /v1/inbox/calendar`,
`GET/PUT /v1/inbox/settings`, `POST /v1/inbox/test`, `/model/test` and `/collect`, `GET /v1/inbox/rules`. People:
`POST /v1/people/{id}/emails`, `DELETE /v1/people/{id}/emails/{address}`, and `may_email_household` on `PATCH /v1/people/{id}`.
Jobs: `inbox_collect` (every 15 minutes), `inbox_read` (every 5 minutes), `inbox_daily` (07:53).
