# E-paper screen (`epaper`)

A picture of what matters now for an e-paper screen that wakes, fetches it and sleeps: 800 by 480, black and white, with the day and time and up to six panels on each of up to five pages (the weather, trains home, jobs due, the battery, anything the assistant answers). The screen's buttons change page or run a Home Assistant scene, and its own sensors (indoors, its outdoor sensor, its battery) come back to World Assistant and Home Assistant. Speaks TRMNL's own-server protocol; a SwitchBot Weather Station can use it once open firmware for it is published.

On the home network a screen needs no token. Pick the panels and see the picture on the E-paper page.

| | |
|---|---|
| Role | Output: gets things to you |
| Reads | the assistant's answers (each panel is a tool); a screen's own sensors and buttons, as it sends them; Home Assistant: its address and token, to run what a button is set to |
| Gives | a picture for an e-paper screen (800 by 480, black and white), and TRMNL's own-server calls; Home Assistant: each screen's temperature, humidity, outdoor sensor, battery and signal (MQTT discovery) |
| **Controls** | Home Assistant: the scene, script or button a screen's button is set to run, or the switch or light it toggles |
| Endpoints | `/v1/epaper`, `/epaper`, `/api/display`, `/api/setup` |

## Files

- `api.py`: The e-paper screen: a picture of what matters now, 800 by 480 in black and white, for a screen that wakes, fetches it and sleeps (a TRMNL, or a SwitchBot...
- `page.py`: The e-paper screen page: the picture as the screen shows it, which panels it has, and how to point a screen at it.
- `render.py`: Drawing the e-paper screen: 800 by 480, black and white only (1 bit), the size of the SwitchBot Weather Station's 7.5-inch panel and of a TRMNL. A black...

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
