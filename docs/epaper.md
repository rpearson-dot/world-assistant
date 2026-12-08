# E-paper screen

A picture of what matters now, for an e-paper screen on a wall or a shelf that wakes, fetches a picture and sleeps.

- **The picture:** 800 by 480 pixels, black and white (1 bit), under 10 KB as a PNG. A black band with the day and the
  time, then up to six panels. Each panel is an answer the assistant gives (the weather, trains home, household jobs
  due, the solar battery, the next buses, bank holidays and the rest), so anything it can tell you without being asked
  more can be on the screen. Emoji are left out; text that does not fit ends with "…".
- **Choose the panels** on the **E-paper screen** page (linked from Inside, Home): add, order and remove them (six at most), give the band a heading of
  your own, and set how often the screen wakes. The page shows the picture as the screen will.
- **A panel that fails** (a module not set up, or no answer within 8 seconds) says so in its box; the others still draw.
  The picture is kept for a minute.

## Pointing a screen at it

- **TRMNL**, or any screen using TRMNL's "bring your own server" set-up: give it this server's address. It asks
  `GET /api/display`, which answers with a signed link to the picture (good for 15 minutes) and how long to sleep.
  On the home network it needs no key; from elsewhere it sends a client token (Settings, Clients) as its
  `Access-Token`. `GET /api/setup` (its first call) is answered on the home network only.
- **Anything that shows a picture from a web address:** `GET /v1/epaper/screen.png`, or `/v1/epaper/screen.bmp` for
  older firmware. From the home network no token is needed; elsewhere send one as `Authorization: Bearer ...`.
- **SwitchBot Weather Station** (model W8902500, the same 7.5-inch 800 by 480 panel): its own firmware only shows
  SwitchBot's screens. A published project shows its chip (Beken BK7236) can take other firmware through a serial
  header reached by cutting the case, but that firmware is not published yet. When it is, either way above works.
