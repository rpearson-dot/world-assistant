# Cards

Greetings cards from your own picture and words, on A4 paper you cut and fold. Under **Tasks, Cards** (add it to your menu
with **Your menu** if it is not there).

## When one is offered

Home says "Make a card: Person A's birthday" two weeks before (Cards settings: 1 to 60 days), until the card is printed or
you press **Not this one**. Days come from:

- **dates of birth** on the People page;
- **the shared calendar**, when its private address is set on the Inbox page. Yearly events come round each year;
- **events accepted** from emails and scans.

An event counts by what it is called: a birthday, anniversary, wedding, christening, new baby, engagement, retirement or
graduation. "Buy a birthday present" does not. Nobody is offered a card for their own birthday. Birthdays that are only in
someone's contacts are not seen: put them in the shared calendar, or use **Make another card**.

## Making it

- **Front:** a picture (JPEG, PNG, WebP or an iPhone's HEIC: chosen, dropped on the page or pasted), filling the front or with a white border and the words beneath.
  Move it with the sliders, and choose the words, lettering, size and colour. Emoji cannot be printed in these letterings;
  the page says what is left out.
- **Inside**, one of:
  - **blank**, to write in by hand;
  - **a plain-paper insert**: the words on ordinary paper, cut 3 mm smaller on each open side and glued in at the fold.
    It works with any photo paper;
  - **printed on the back.** Only for paper made for it, such as double-sided matte. Glossy photo paper takes ink on one side.
- **Back:** a few small words, if you like.
- **Envelope:** tick **Print an envelope too** for one that fits the card, from a sheet of ordinary A4 paper (100 gsm or more is
  sturdier). Give a name and address, and who it is from, or leave them empty to write by hand. Cut along the solid line, fold back along the
  dashes so the words stay outside (the two tabs first, then the back), glue the tabs to the back, and close it with the flap.

### From your own PhotoPrism

In the Cards settings give PhotoPrism's address and an app password (made in PhotoPrism under Settings, Account, Apps and Devices), then **Save and
test**. A card's front then has **From PhotoPrism**: it opens on photos of whoever's birthday it is, and you can search for anyone else, or by words.

- People are found by the **names given to faces in PhotoPrism**. "Ann" finds Ann Example if she is the only Ann there; if there are several, you
  choose, and it is remembered for next time.
- Photos marked private, and videos, are left out. What the app password cannot see is not found.
- World Assistant only reads. The photo you choose is copied into the card (up to 3840 dots, whatever PhotoPrism is set to make); the rest stay where they are.
- The password stays on your server, and someone World Assistant does not recognise cannot look through the photos.

The picture is kept no larger than a card needs, without what the camera wrote in it (where it was taken, say).

## Size

Folded, a card is **110 × 158 mm**: 2 mm to spare on every side of a C6 envelope (114 × 162 mm). Or 5 × 7 inches
(127 × 178 mm), for the envelopes sold for that size. The picture runs 3 mm past the cut, so a cut a little out leaves no white edge.

## Cutting: by hand or by machine

Under **Print it**, choose how you will cut it; it is remembered.

- **By hand:** red marks clear of the card to line a ruler up with, and a dashed mark at the fold.
- **By machine,** for a cutter that scans the sheet and cuts round what it sees (Brother's ScanNCut, Direct Cut): a solid
  border, with no other marks and no picture past it. The border's outer edge is the exact size of the card. To lose the
  line itself, set the machine to cut slightly inside the outline. Inserts and envelopes get the same. Not yet tried on a real machine: test on plain paper first.

## Printing

**Get the PDF** and print it from any device. Choose **actual size** or 100%, never "fit to page": the card would come out small.
On a phone, **Share or print the PDF** opens the usual share sheet.

**Print from here** sends each side to your printer at its exact size, using the printer on the Scans page or the address in
the Cards settings. It works with printers that take AirPrint or Mopria jobs (IPP on port 631) and nothing else: no driver. Choose the
paper and tray as the printer names them; they are remembered. Nothing prints until you press it. An A4 page is sent to
that printer on your own network, and nowhere else. A printer that wants the connection encrypted gets that (its own certificate is
accepted: there is nobody to vouch for a home printer's).

**Two sides.** Print the outside, let it dry, turn the sheet over sideways like a page of a book, and print the inside. Printers
differ in which way up that comes out, so the first time open **First time? Try it on plain paper**: print both sides of the
test sheet and hold it up to the light. If "TOP" is at opposite ends, say so and the inside is turned from then on. If the small
rulers do not line up, move the inside by the difference.

## For the technically minded

The envelope is World Assistant's own shape: the card and 5 to 6 mm of room (4 mm for 5 × 7 inches).

`draw.py` draws a side at the printer's own resolution (300 dpi for the PDF); `ipp.py` sends it as PWG raster, or Apple raster, or a
JPEG when a printer takes neither (then the printer sets the size, and the page says to check it). The letterings are EB Garamond,
Nunito, Caveat, Great Vibes and Fredoka, under the SIL Open Font License (`app/modules/cards/fonts/LICENSE.txt`).
