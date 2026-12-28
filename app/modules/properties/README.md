# Properties (`properties`)

The houses whose post and energy World Assistant looks after, this one and any other: each with its address, postcode and meter numbers, the emailed and scanned documents that are its (tied by its postcode or meter numbers, never by anyone's name, or by hand), and its bills compared in Tariff Compare apart from this house's.

Add one from one of its bills (Add a property from this bill on the Inbox or Scans page) or by hand.

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | the inbox: emailed, pasted and scanned documents' words (postcodes and meter numbers) |
| Gives | the houses looked after, each with its documents and its bills compared |
| Needs | [inbox](../inbox/) |
| Uses when there | [tariffs](../tariffs/) |
| Endpoints | `/v1/properties`, `/properties` |
| Scheduled jobs | `properties_match` |
| Assistant tools | `property_documents` |
| Plugs into | `assistant.tools` |

## Files

- `api.py`: Properties (module "properties"; docs/properties.md): the houses whose post and energy World Assistant looks after, this one and any other. Documents in the...
- `match.py`: Which property a document is for, from its words: the property's postcode, or its electricity or gas meter number. Never by anyone's name. And a property's...
- `page.py`: The Properties page (Home and life): the houses World Assistant looks after, each with its documents and its bills compared. The page holds no data; it...
- `tools.py`: The assistant's tool for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
