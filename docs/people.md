# People (core)

World Assistant's core knows who is using it. This is part of the core (`app/people/`), not an optional module,
because sign-in cannot depend on a module being on.

## What it does now
- Keeps a list of people: a display name, a role (`admin` or `user`) and the sign-in login that identifies them. `/v1/people` (main token, the home network or a full client).
- Matches a request to a person when it came through this install's Tailscale sidecar and carried a signed-in login (`app/localnet.py` believes that header only from the sidecar's own address). Anything else is simply not matched, and cannot hold elevated rights.
- Writes the person on each audit-log entry for a change.
- **One page for people:** People and access (`/people`) holds the people list (add, disable, clear sign-in methods), your sign-in methods, admin mode, the break-glass account and the shadow report.
- **Sign-in methods** (`/v1/me`): an **authenticator app** (any app that makes six-digit codes, RFC 6238) and/or **passkeys** (a phone's or computer's own unlock, WebAuthn). Backup codes (eight, each works once) for a lost authenticator. Authenticator secrets are sealed with a key kept in the keys folder (`people_key`), not in the database. Passkeys work only on the address they were made on and only over https (the tailnet address); the authenticator app works anywhere.
- **Admin mode (elevated rights).** An admin confirms it is them with a passkey, an authenticator code or a backup code, and holds elevated rights for 15 minutes (`people.elevation_minutes`, 5 to 60) or until they press Done. The browser holds a random cookie; the database holds only its hash. Five wrong answers lock it for five minutes. The other admins get a notification each time.
- **Recovery.** The other admin clears someone's sign-in methods (`DELETE /v1/people/{id}/credentials`), and the person adds new ones. Nobody can clear their own this way.
- **Shadow report** (`GET /v1/people/shadow`, shown on the page): each change that is critical to the household (the radiator valves, the inverter's charge windows, handing World Assistant control), core to World Assistant (keys, backups, updates, outside modules) or about people is recorded with whether the person held elevated rights (the list is in `app/people/classes.py`, with the test for what counts). **Nothing is refused yet**: it only says what would have needed admin mode. The last admin cannot be demoted or disabled.

- **System accounts.** The updater has its own token (an `api_client` row with `system = true`, made by the API at start, written to `updater_token.txt` in the keys folder). It can make only the updater's calls (`app/people/system.py`), so the updater's reports are not guarded by admin mode: the request to update is. It shows in the audit log as "Updater". The updater falls back to the main token if its own is missing or refused.
- **Break-glass account** (`app/people/breakglass.py`; People and access page): a generated username and password, shown once with Copy buttons, a slow hash kept. One power: clear a person's sign-in methods, from the home network only, with a five-try lockout, an alert to every admin and a log line. Making a new one replaces the old.

- **From the server itself** (`app/people/reset_cli.py`): when nobody can confirm it is them and there is no break-glass
  password to hand, run this on the server:

  ```bash
  docker compose exec -it api python -m app.people.reset_cli
  ```

  It lists the people, asks whose sign-in methods were lost and has you type their name, then clears them so they can add new
  ones. It gives nobody a role and signs nobody in. It works with the web pages and Tailscale down, asks at the keyboard only,
  is in the audit log as "server console", and tells the administrators. Whoever can run it already controls the server.

## Pocket ID (on trial)
An optional sign-in service on its own tailnet address (`docker-compose.pocketid.yml`). Each person can link their account there and test it; World Assistant records and compares, and grants nothing ([pocket-id.md](pocket-id.md)).

## What is planned
Enforcing the rules once the shadow report reads right; per-person and per-item grants for a full user; the view levels (who may see what) applied at the data. The design lives outside this repository.

## For module authors
A module may ask who is acting or not care, and never keeps user details of its own (see docs/module-sdk.md, rule 3).

```python
from app.people import current_person   # declare Module(people="aware")

person = await current_person(request)  # a Person(id, name, role), or None when unknown
```

None means unknown: behave as you did before people existed.

## Profiles and schools
Each person has a short profile, kept only on your server, to plan for them. **Adult or child** is the one thing
asked; the rest is optional: born, school (children), lunch (school dinners, packed lunch or at home), diet,
allergies and notes. Admins edit profiles on the People page (Profiles).

**Schools** (also on the People page) each hold their own term dates, holidays, INSET days and notes; what is over is
taken out each night. A child's profile names their school. The bus route log follows a school's days
([bus-log.md](bus-log.md)), and Home and life's week's menu shows each day's school days, who needs which lunch, and
who has a diet or allergies. Upgrading turns the bus route log's saved calendar, if there was one, into the first
school.

API: `PUT /v1/people/{id}/profile`; `GET`/`POST /v1/people/schools`, `PUT`/`DELETE /v1/people/schools/{id}`;
`GET /v1/people/days?days=7` (each day's bank holiday, schools and lunches, and the diets). A module reads them from
`app.people.schools` and `app.people.profiles` (declaring `people="aware"`).

## Email addresses, and who may email Home and life
Each person's addresses are the one from their Pocket ID account (kept when they link or test; Pocket ID supplies the address and grants nothing) and any added on the People page. An address two people have belongs to neither until one is changed. **May email Home and life** lets a person forward mail to the shared inbox ([inbox.md](inbox.md)); it counts only while they are active and have an address. A module asks `app.people.mail_senders(engine)` and `addresses_of(engine, person)`.

## Nothing about a household in this repository
The repository is public. It holds the mechanism only. No names, logins, addresses, enrolment links or recovery details appear in code, tests, docs, the changelog or commit messages: examples use `Person A` and `a@example.test`. The people themselves live only in the database on your server and in its backups. `scripts/check-private-names.py` reads a private list of words from `WA_PRIVATE_DENYLIST` (a CI secret, comma or newline separated) and fails the build if any appear in a tracked file; with the variable unset it does nothing.
