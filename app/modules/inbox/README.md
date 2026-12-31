# Shared inbox (`inbox`)

School, club and shopping emails forwarded to one shared address, read for you: who first sent each, its PDFs (scanned letters too), calendar files and trusted links, then events, things to do and shopping suggested on Home and life. Accepted events go to each person's own calendar as invitations; things to do are reminded like any household job. Only people allowed to (People page) can send to it; anyone else's email is set aside unread. Scanned post and the archive are modules of their own.

Needs the shared mailbox's app password (Gmail: 2-Step Verification, then an app password). A model to read the wording is optional: the bundled Ollama (offered by setup, used by itself once running), one you run (Ollama or OpenAI-compatible) or Claude's API. Nothing is added until it is accepted, unless a kind of sender is set to act by itself.

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | the shared mailbox (IMAP, read-only), with emails forwarded by the people allowed to; their attachments and the links on trusted sites; a model, if one is chosen (yours, the bundled Ollama, or an API) |
| Gives | events as calendar invitations, things to do on Home and life, items on the shopping list; notifications: an email received, things to review, the week ahead |
| Keys | `inbox_app_password`, `inbox_ical_url`, `inbox_llm_api_key` |
| Uses when there | [shopping](../shopping/), [archive](../archive/), [scans](../scans/), [recipes](../recipes/), [tariffs](../tariffs/), [properties](../properties/) |
| Endpoints | `/v1/inbox`, `/inbox` |
| Scheduled jobs | `inbox_collect`, `inbox_read`, `inbox_daily`, `inbox_look` |
| Assistant tools | `inbox_coming_up`, `inbox_to_review` |
| Plugs into | `home.today`, `assistant.tools`, `household.due` |

## Files

- `admit.py`: Which emails are read: only those from a person allowed to email Home and life, proved to come from their address, or proved to have been forwarded, or sent...
- `api.py`: /v1/inbox: the shared inbox for Home and life.
- `dates.py`: Dates and times in a UK household's emails, read without a model: "Friday 9 January", "9th Jan 2027", "09/01/27", "tomorrow", "next Tuesday", "3.30pm",...
- `docs.py`: Attachments as text: PDFs (with OCR for scanned pages), Word and Excel files, photos of letters, and calendar files.
- `extract.py`: From an email's text to proposals: events, things to do and orders, each with where it came from.
- `howread.py`: How an email or scanned document was read, step by step, for the "How it was read" panel: how the text of each attachment was got (its own text, or...
- `invite.py`: Calendar invitations (iCalendar, RFC 5545 and 5546): an accepted event is sent from the shared address to the people it is for, and lands in their own...
- `kinds.py`: What a message is, as you say it: post (the default: read for events, things to do and filing), a recipe (to the Recipes page) or something to archive (a...
- `links.py`: Links in an email, read only when that is safe.
- `llm.py`: The model that reads an email's free text, as the household chooses on the Inbox page:
- `mailbox.py`: The shared mailbox: read over IMAP, never changed; calendar invitations sent over SMTP. Both with the account's app password (Gmail: 2-Step Verification on,...
- `modelcheck.py`: Checks the bundled Ollama's model before Ollama is allowed to start (the `model-check` service).
- `models.py`: The bundled Ollama's models, chosen on the Inbox page (docs/inbox.md, "The model").
- `orders.py`: A shop's email about an order: one card for the order, never a list of jobs.
- `page.py`: The Inbox page (/inbox, under Tasks): what the shared inbox found in the household's emails and scanned post, to accept or ignore; the scanner; the records...
- `pipeline.py`: The shared inbox's steps: collect, admit, unwrap, sort, read the attachments and safe links, extract, propose.
- `sort.py`: Which kind of email it is, from who first sent it: school, activities (scouts, guides, clubs), shopping, or unsorted.
- `tools.py`: The shared inbox's assistant tool, served with the rest over MCP (/mcp) and to Siri (/v1/ask).
- `unwrap.py`: Unwrapping a forwarded email: who first sent it, when, its subject, its text and its attachments, and the note the forwarder typed above it.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
