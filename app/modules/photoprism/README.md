# PhotoPrism (`photoprism`)

Your own PhotoPrism photo library, looked through for the parts of World Assistant that want a picture: photos found by the people named in them or by words. Cards opens on photos of whoever's birthday it is. It only reads, and leaves out private photos and videos.

Give its address, and an app password made in PhotoPrism (Settings, Account, Apps and Devices).

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | your own PhotoPrism: its photos, and the names given to faces (when you look for one) |
| Gives | photos to choose from, by person or by words (Cards) |
| Keys | `photoprism_url`, `photoprism_token` |
| Endpoints | `/v1/photoprism` |
| Plugs into | `key.test` |

## Files

- `api.py`: PhotoPrism (module "photoprism"; docs/photoprism.md): your own photo library, looked through for the parts of World Assistant that want a picture (a card,...
- `library.py`: Your own PhotoPrism: photos found by who is in them (the names given to faces there), or by any words.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
