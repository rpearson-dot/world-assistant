# Rooms (`rooms`)

Home Assistant's floors and rooms, copied in, with quiet hours and a target temperature per room, and the radiator valves in them (battery alerts, and control when you switch it on).

Home Assistant stays the source of truth for the rooms; needs its address and token on the Home Assistant page

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | Home Assistant: floors, rooms, devices, room temperature sensors and radiator valves |
| Gives | notifications: radiator valve batteries |
| **Controls** | the radiator valves in Home Assistant: their target temperature, a couple of degrees at a time and at most hourly (an on/off switch on the Rooms page) |
| Endpoints | `/v1/rooms`, `/rooms` |
| Scheduled jobs | `rooms_step` |

## Files

- `__init__.py`: Rooms: Home Assistant's floors and areas copied in, with quiet hours per room.
- `api.py`: Rooms (/v1/rooms): Home Assistant's floors and areas as World Assistant keeps them, with each room's quiet hours and the devices in it. Home Assistant is...
- `page.py`: The Rooms page (/rooms, Inside → Rooms): heating and cooling and the rooms together. At the top the whole house (the thermostat, the heat pump, the air...

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
