# Pocket ID: a sign-in service, on trial

[Pocket ID](https://pocket-id.org) is a small sign-in service (OpenID Connect) that signs people in with a passkey. It
is the candidate for World Assistant's shared sign-in, so that other apps (and products built on the same core) can
trust one sign-in instead of each keeping its own.

**On trial means it grants nothing.** Each person can link their Pocket ID account to themselves in World Assistant,
and test it again whenever they like. World Assistant records which account it is, its groups, and whether each test
agrees. Who someone is still comes from their Tailscale login (docs/people.md), and admin mode still uses the
authenticator app, passkeys and backup codes you have now. Enforcing comes later, once it has been tried.

## Add it
1. In the Tailscale admin console, create one more auth key (for Pocket ID's own device).
2. Run `scripts/setup.sh` and answer **y** to *Add Pocket ID?* It asks for your tailnet's name and the auth key, makes
   the encryption key, adds `docker-compose.pocketid.yml`, and makes Pocket ID's data folder (owned by user 65532, which
   Pocket ID runs as). On Unraid it uses the pool's own path (`/mnt/<pool>/...`) when the folder is on one pool:
   SQLite on the merged `/mnt/user` view can be corrupted. Then `docker compose up -d`.
3. Open `https://id.<your tailnet>.ts.net` (the address itself, not `/setup`, which is the sign-in page) straight away.
   It shows **Set up Pocket ID**: create the admin account and add a passkey. Until you do, anyone who can reach the
   address can create it.
   Then, under Administration: add a group, the World Assistant OIDC client (allowing that group), and each person
   with **Login code…** so they can add their own passkey.
4. Share the `id` device with the family in the Tailscale admin console, as you did for World Assistant.

Pocket ID has no port on your home network: browsers reach it through its own Tailscale device (HTTPS, Funnel off).
Passkeys are tied to that address for good, so keep the name (`WA_POCKETID_TAILSCALE_NAME`, default `id`). It appears
in public certificate logs.

## Connect World Assistant to it
1. In Pocket ID, add an **OIDC client** called World Assistant. Give it the **callback URL** shown on World Assistant's
   People and access page (Sign-in service card): `https://<World Assistant's tailnet name>/people/oidc/callback`.
   Choose the groups who may use it (a new client lets nobody in until you do).
2. On the People and access page, paste its **client ID** and **client secret**, set **Trial** to *On: link and compare
   only*, and Save. The Pocket ID address is filled in from the compose file. **Test connection** checks World Assistant
   can read its configuration and signing keys on the internal network.
3. Each person, on World Assistant's tailnet address: **Link my Pocket ID**, sign in there with their passkey, and come
   back. The table on the page shows who has linked which account and the last result.

| Result | Meaning |
|---|---|
| Linked | First time: this account is now linked to you |
| Same account | A later test came back with the same account |
| Different account | A later test came back with another account; the link is unchanged |
| Already linked to someone else | One Pocket ID account can be linked to one person only |

## How it works
Standard OpenID Connect for a web app: the authorisation code flow with PKCE (S256), a one-time `state` and `nonce`
kept for five minutes against the person who started it, and the code exchanged on the internal network
(`http://pocket-id:1411`). The ID token is checked here: its signature against Pocket ID's published keys (asymmetric
algorithms only), issuer, audience, expiry and nonce. The return address carries no token: it is accepted only over
the tailnet, from the person who started that attempt. No cookie or session is set.

The client secret is a key (`pocketid_client_secret`), kept with World Assistant's other keys, never in the database.
Settings are in `app_setting` (`people.oidc`). Endpoints: `GET /v1/me/oidc`, `POST /v1/me/oidc/link`,
`DELETE /v1/me/oidc`; for admins `GET|PUT /v1/people/oidc` and `POST /v1/people/oidc/check`.

## If it does not start
- **"isn't writable by user 65532"**: `chown -R 65532:65532` the folder in `WA_POCKETID_DATA_DIR` (setup.sh does this).
- **The Tailscale container logs "node not found"**: its saved device was removed in the admin console. Make a new auth
  key and give it to `scripts/setup.sh`, which clears the saved device. Remove the old `id` machine first, so the new
  one keeps the name.

## Backups and updates
- Pocket ID keeps its data in `WA_POCKETID_DATA_DIR` (default `WA_DATA_DIR/pocket-id`; SQLite). World Assistant's own backups hold only World
  Assistant's tables, so include that folder in your appdata backup, **and keep `pocketid_encryption_key.txt` with it**:
  without the key the data cannot be read.
- Its version is pinned in the compose file (`WA_POCKETID_TAG`) and moves with World Assistant's releases. Its
  heartbeat and version check are switched off.
- Linked accounts are World Assistant's own table (`person_oidc`), in its backups.

## Removing it
Set the trial to Off, take `docker-compose.pocketid.yml` out of `COMPOSE_FILE` (run `scripts/setup.sh` again and answer
**n**), and `docker compose up -d --remove-orphans`. Nothing in World Assistant depends on it.
