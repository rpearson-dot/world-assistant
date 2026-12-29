# Discovery (`discovery`)

What each device on your network probably is (its adapter's maker, its name, what it looks up) and the module that would suit it.

Reads what the UniFi gateway log and Pi-hole have seen and the IEEE register of adapter makers. Changes nothing

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | the IEEE register of MAC address prefixes (weekly) |
| Gives | what each device probably is, and the module that would suit it |
| Needs | [network](../network/) |
| Uses when there | [ocpp](../ocpp/), [ovms](../ovms/) |
| Endpoints | `/v1/discovery`, `/discovery` |
| Scheduled jobs | `discovery_oui` |
| Assistant tools | `what_is_on_the_network` |
| Plugs into | `assistant.tools`, `device.describe` |

## Files

- `api.py`: Discovery (/v1/discovery, In the home → Discovery): what each device on your network probably is, and the module that would suit it. Reads what the Network...
- `devices.py`: Devices Discovery has guessed at (`device.describe`; module SDK 8): a network device that looks like something a module could look after, and that no module...
- `identify.py`: What a device on your network probably is, and what World Assistant could do with it. Pure.
- `page.py`: The discovery page (/discovery, In the home → Discovery): what each device probably is and what World Assistant could do with it. The page holds no data and...
- `tools.py`: The assistant's tool for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
