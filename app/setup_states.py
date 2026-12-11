"""The words a setup check answers with, best first: ready (working), limited (works, better with a key), waiting (set
up, no run yet), off (turned off here), missing (needs a key or a step), failing (set up, but the last run failed).

Kept on their own so a module can use them without bringing in the setup checklist (which knows about Home Assistant
and MQTT)."""

READY, LIMITED, WAITING, OFF, MISSING, FAILING = ("ready", "limited", "waiting", "off", "missing", "failing")
