# Cards (`cards`)

Greetings cards from your own picture and words, offered when a birthday, an anniversary or a wedding is coming up (from dates of birth, the shared calendar and events accepted from emails and scans): printed on A4 with lines to cut and fold on, the inside left blank, printed on the back or on a plain-paper insert, as a PDF or straight to your printer.

Cards fit a C6 envelope. Photos can come from your own PhotoPrism: give its address and an app password. To print from here it uses the Scans page's printer, or the address in its settings.

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | dates of birth on the People page; the shared calendar, and events accepted from emails and scans (Inbox); pictures you upload, or choose from your own PhotoPrism; your printer: its papers and trays (IPP) |
| Gives | an offer on Home to make a card for a day coming up; greetings cards to print on A4, as a PDF with lines to cut and fold on |
| **Controls** | your printer, when you press Print (on your own network) |
| Keys | `photoprism_url`, `photoprism_token` |
| Uses when there | [inbox](../inbox/), [scans](../scans/) |
| Endpoints | `/v1/cards`, `/cards` |
| Scheduled jobs | `cards_occasions` |
| Assistant tools | `cards_coming` |
| Plugs into | `home.today`, `assistant.tools`, `key.test` |

## Files

- `api.py`: Cards (module "cards"; docs/cards.md): greetings cards made from a picture and some words, offered when a birthday or another day for one is coming, and...
- `draw.py`: A card drawn for A4: its outside, its inside, a plain-paper insert, an envelope and the test sheet, each with lines to cut and fold on.
- `ink.py`: The colours a new card starts with: ink on paper, the same whatever the page's theme.
- `ipp.py`: Printing straight to a printer on the home network, with the Internet Printing Protocol (IPP, RFC 8010 and 8011): what AirPrint and Mopria printers speak. A...
- `occasions.py`: Birthdays and other days to make a card for: from people's dates of birth (People), the shared calendar, and events accepted from emails and scans (Inbox)....
- `page.py`: The Cards page (Tasks): what is coming up, and one card at a time: its front, its inside, then printing it a side at a time with how to turn the paper. The...
- `photos.py`: Pictures for a card from your own PhotoPrism: found by who is in them (the names given to faces there), or by any words.
- `tools.py`: The assistant's Cards tool: the birthdays and other days coming up for a card, and whether one is made. It only reads.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
