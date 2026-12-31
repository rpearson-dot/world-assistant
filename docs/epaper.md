# E-paper screen

A picture of what matters now, for an e-paper screen on a wall or a shelf that wakes, fetches a picture and sleeps.

- **The picture:** 800 by 480 pixels, black and white (1 bit), under 10 KB as a PNG. A black band with the day and the
  time, then up to six panels. Each panel is an answer the assistant gives (the weather, trains home, household jobs
  due, the solar battery, the next buses, bank holidays and the rest), so anything it can tell you without being asked
  more can be on the screen. Emoji are left out; text that does not fit ends with "…".
- **Choose the panels** on the **E-paper screen** page (linked from Home): add, order and remove them (six at most), give the band a heading of
  your own, and set how often the screen wakes. The page shows the picture as the screen will.
- **A panel that fails** (a module not set up, or no answer within 8 seconds) says so in its box; the others still draw.
  The picture is kept for a minute.

## Pages, buttons and the screen's own sensors

- **Pages:** up to five, each with its own name and up to six panels. The band shows a dot for each page (the current
  one filled) and the page's name.
- **Buttons:** up to four, each with a job when pressed and another when held: previous page, next page, first page,
  draw again, or run something in Home Assistant (a scene, script or button; or toggle a switch, light or fan; never a
  lock). A screen tells World Assistant with `POST /v1/epaper/button` (`button`, and `long` for held); the answer is the
  picture to show now, so the page changes at once. Each screen keeps its own page.
- **Its sensors:** a screen sends what it reads with `POST /v1/epaper/report`: `temperature`, `humidity`,
  `outdoor_temperature`, `outdoor_humidity`, `outdoor_battery` (an outdoor sensor it hears over Bluetooth),
  `battery_pct`, `battery_v`, `rssi`. TRMNL's battery and signal come with every `/api/display`. They show on the
  E-paper page under Screens, in a "This screen's sensors" panel, and in Home Assistant as a device of their own
  ("E-paper screen", through MQTT when it is set up), so a screen given new firmware keeps its thermometer and its
  outdoor sensor.

## Pointing a screen at it

- **TRMNL**, or any screen using TRMNL's "bring your own server" set-up: give it this server's address. It asks
  `GET /api/display`, which answers with a signed link to the picture (good for 15 minutes) and how long to sleep.
  On the home network it needs no key; from elsewhere it sends a client token (Admin → Modules → System → Clients) as its
  `Access-Token`. `GET /api/setup` (its first call) is answered on the home network only.
- **Anything that shows a picture from a web address:** `GET /v1/epaper/screen.png`, or `/v1/epaper/screen.bmp` for
  older firmware. From the home network no token is needed; elsewhere send one as `Authorization: Bearer ...`.
- **SwitchBot Weather Station** (model W8902500, the same 7.5-inch 800 by 480 panel): its own firmware only shows
  SwitchBot's screens. A published project shows its chip (Beken BK7236) can take other firmware through a serial
  header reached by cutting the case, but that firmware is not published yet. Replacing the firmware loses everything
  SwitchBot's does (its buttons, its own thermometer, its outdoor sensor link) unless the new firmware does them
  itself; the calls above are what it would use for each. Before flashing, copy SwitchBot's firmware off the device
  through the same serial header, so it can be put back.
