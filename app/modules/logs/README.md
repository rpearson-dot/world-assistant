# Logging (`logs`)

Every log in one list, filtered by where it came from and how serious it is: what modules report, changes made, the charger's own lines and messages, and network events. Always available, so a module's logs can be read even after it has been switched off over a fault.

| | |
|---|---|
| Role | Output: gets things to you |
| Gives | a syslog server, when chosen: every World Assistant process's log (the bundled wa-logs or yours) |
| Uses when there | [ocpp](../ocpp/), [network](../network/) |
| Endpoints | `/v1/logs`, `/logs` |

## Files

- `__init__.py`: Logs: one place for the raw, diagnostic feeds that used to clutter the feature pages — the charger's own syslog, the OCPP protocol frames, and the network...
- `api.py`: The Logs API (/v1/logs): the raw diagnostic feeds, read straight from their tables. This module is core and never switched off, so the logs stay readable...
- `page.py`: The Logs page: one list of everything, filtered by where it came from and how serious it is, and where to send the logs. It holds no data and never builds...

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
