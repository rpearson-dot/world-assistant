# Runbook

## Build locally and run

```bash
bash scripts/setup.sh      # asks where things live, about Home Assistant and routing, then starts
docker compose ps          # all services running / healthy; migrate exited 0
```

Or by hand: `cp .env.example .env`, edit it, `bash scripts/init-secrets.sh`, put keys in the secret files,
`docker compose up -d --build`. Re-run `setup.sh` any time to change answers; Enter keeps each current value.

Optional extras: add `-f docker-compose.routing.yml` for Valhalla and
`-f docker-compose.hardened.yml` for the read-only, capability-dropped containers.

## Run a released image (immutable)

Releases are published to `ghcr.io/rpearson-dot/world-assistant`. Deploy by digest, never by tag.
To make a release: in the pull request being released, run `scripts/bump-version.sh X.Y.Z` (it sets
`pyproject.toml`'s version and moves the `## [Unreleased]` entries under `## [X.Y.Z] - today`), merge it, then
GitHub > Actions > Release > Run workflow and enter the version. It creates the tag `vX.Y.Z`. There is no separate
release pull request.

The release is **gated** (`scripts/release-gate.sh`, no override). It refuses to start unless the commit is
the tip of `main`, the version has not been released before, the files say they are that version, and the CI
checks `test`, `secrets`, `image`, `stack` and `rollout` have succeeded. A squash merge makes a new commit with
the pull request's files, so when the commit on `main` has exactly the files of the pull request's last commit, the
checks that passed on the pull request count and the release does not wait for CI to run again on `main`. If `main`
moved on while the pull request was open, `main`'s own CI must pass. If CI is still running it waits up to 5
minutes; if a check has failed it stops at once.

CI skips its slow checks when a change cannot affect them (`scripts/ci-changes.sh`): the staged update
(`rollout`) runs only for migrations, the deploy and update scripts, the compose files, the image and its locked
dependencies and the start-up code; the PostgreSQL and OpenBao upgrades, the updater and off-site backup images and the supermarket service only for their
own files. Everything runs every night on `main`, so nothing goes unchecked for more than a day.

1. Find the digest in the GitHub release notes and verify the signature
   ([docs/security.md](security.md)).
2. One-off, only while the image package is private (GitHub > your profile > Packages > the package >
   Package settings > Change visibility makes it public and this step unnecessary): log in so the host can
   pull it, using a read-only token (`read:packages`) created for this purpose:
   `echo "$TOKEN" | docker login ghcr.io -u rpearson-dot --password-stdin`
3. Set the image in `.env`: `WA_IMAGE=ghcr.io/rpearson-dot/world-assistant@sha256:<digest>`
4. Deploy without building:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.hardened.yml pull
   docker compose -f docker-compose.yml -f docker-compose.hardened.yml up -d --no-build
   ```
5. Check Settings > System: the version and commit shown must match the release.

## Upgrade and roll back

- **Update now, the same way as the nightly update:** `bash scripts/auto-deploy.sh --now` (newest release, signature
  checked, backup, page check, rollback on failure; works with the switch off).
- **Pinned image and files kept together:** with `WA_IMAGE` set, `scripts/sync.sh` takes the newest release (not main;
  `--main` for main), and `scripts/deploy.sh` moves the pin to the files' release if they differ, or stops and says why.
- **Upgrade:** `bash scripts/deploy.sh` (with `WA_IMAGE` set to the release digest when using a released
  image). It takes a backup first, then updates in stages with no gap when the stack is running
  ([staged updates](#staged-updates-no-gap)), or starts everything when it is not. It shows your secrets check.
  `--infra` brings Postgres, Redis and the other containers to their newest images (the nightly update does that).
- **Roll back:** set `WA_IMAGE` to the previous digest and run `up -d --no-build`. Migrations are
  forward-only in production; if the release added a migration, restore the backup taken before
  upgrading instead of downgrading (see [backup.md](backup.md)).

## Moving the database to PostgreSQL 18 (one time)

Installs from before 0.24.0 run PostgreSQL 16. `bash scripts/pg-upgrade.sh` copies the data to PostgreSQL 18 on a
new folder, checks every row and page, and goes back by itself if anything fails. See
[docs/postgres-upgrade.md](postgres-upgrade.md).

## Back up and restore

Backups are built into the app: Settings (the Updates and Backups tabs), `scripts/deploy.sh` and `python -m app.backup`.
See [backup.md](backup.md). A full-database dump is still possible:

```bash
docker compose exec -T wa-db pg_dump -U worldassistant -Fc worldassistant > wa-$(date +%F).dump
docker compose exec -T wa-db pg_restore -U worldassistant -d worldassistant --clean < wa-YYYY-MM-DD.dump
```

## Watching itself

Every five minutes the api checks that the worker is alive, that every scheduled job still runs (judged by how often
it has run before) and is not failing three times in a row, that the server and backup disks are under 90% full, and
that the newest backup is under two days old. Early on Sunday the worker **restores the newest backup into a scratch
schema** of the same database, compares every table's rows with the backup's own count, and drops the schema again.
Problems show under Admin → Modules → System → Health and go to your phone once a day while they last ("World Assistant
itself" in Admin → Modules → System → Notifications). `GET /v1/health/watch` returns the same.

The restore check needs room for a second copy of the backed-up tables while it runs.

## Sending the logs to a syslog server

Every World Assistant process (api, worker, listeners and the network listener) writes its log, from every module, to
its own output (`docker compose logs`), and warnings and errors also to the Problems page. To keep them all in one
place as well, choose where on **Logs → Send the logs to a syslog server** (`/logs/forwarding`, or `PUT /v1/logs/forwarding`):

- **Nowhere** (the default).
- **The provided server** (`wa-logs`, part of the stack): daily files in `${WA_DATA_DIR}/logs/<sender>/<date>.log`, one
  folder per process (`wa-api`, `wa-worker`, ...). Files older than `WA_LOG_KEEP_DAYS` (30) are deleted, and the oldest
  go first past `WA_LOG_MAX_MB` (2048). It is reached inside the stack, and on this machine only at
  `127.0.0.1:${WA_LOGS_PORT:-5515}` (for Docker's log driver, below).
- **A server you already have** (rsyslog, syslog-ng, Graylog, a NAS's own): its address, port and UDP, TCP or TLS
  (TLS checks its certificate against the usual trusted roots, or a CA file you name, e.g. one in the keys folder:
  `/keys/syslog-ca.pem`).

Choose the lowest level to send (information and worse by default). **Send a test line** says whether it went (UDP
cannot tell). Every process follows a change within a minute; nothing restarts. Lines are RFC 5424, the app name being
the process and the message id the module, the message the same JSON line the process writes to its output. Sending
never holds a process up: lines wait in a queue and are dropped (and counted on the page) if the server is away.

Logs hold postcodes, addresses and device names: for a server on another machine, prefer TCP or TLS on your own
network.

**The other containers** (Postgres, Redis, the front door) do not run World Assistant's code. Tick **Also the
database, Redis and the front door** on the same page: when you save, the updater (Admin → Modules → System → Updates; it needs to be
installed) adds `docker-compose.logging.yml` to `COMPOSE_FILE` and restarts those three, which takes a few seconds,
and shows it as "Applying settings". Nothing to edit by hand. Docker then sends their output to `wa-logs` over UDP on
this machine, so a log server that is down can never stop them starting; `wa-logs` keeps it, or passes it on unchanged
to your own server when you have chosen one. Untick it, or choose Nowhere, and the updater takes the file out again.

If `wa-logs` says it cannot write to its folder, **Update now** (Admin → Modules → System → Updates) puts the folder right, as does
any apply.

## First data load

On a new install the worker loads fuel stations (with a Fuel Finder key), bus stops and stations, and
postcodes as soon as it starts, rather than at the nightly run. The Setup list in Settings shows them
arrive. By hand:

- **Fuel:** from a stored capture without calling the API again:
  `docker compose run --rm worker python -m app.modules.fuel.sources.fuelfinder.sync --from-capture`.
  Or pull live: `... fuelfinder.sync --pull` (about 4 minutes, UK IP required).
- **Routes:** add places and trips on `/places`, press **Build route** on each. Or
  `docker compose exec worker python -m app.routing build`.

## Secrets

Edit the files in `WA_SECRETS_DIR`, then `docker compose up -d --force-recreate` (containers hold
their own view of the files). To rotate the API token, replace `api_token.txt`, recreate, and use
the new value in the browser.

## Unraid Docker tab icons

The compose files label each container with an icon (`net.unraid.docker.icon`) and the api with a
WebUI link, so they look native in Unraid's Docker tab. Unraid downloads each icon from the api
(`http://127.0.0.1:8010/icons/<name>.png`, or your `WA_API_PORT`) when it first sees the container, so
after an update that adds them, recreate the containers (`docker compose up -d --force-recreate`) and
refresh the Docker tab. If an icon does not appear, open that address in a browser on the NAS to check
it loads. Unraid caches icons, and reads label changes only on container creation. The pictures are
drawn by `deploy/unraid/make_icons.py` (SVG in `deploy/unraid/icons-src/`, rendered to `app/icons/`
with `deploy/unraid/render_icons.py`).

## Troubleshooting

| Symptom | Check |
|---------|-------|
| `/settings` shows 404 | Old image still running: rebuild or pull, `up -d`. |
| A job shows `error`  in Settings | The message is on its row, and in **Admin → Logs** with the traceback; `docker compose logs worker` has the rest. |
| A job shows `interrupted` | The process restarted while it was running. Look in **Admin → Logs** (set Show to everything) for "worker started" lines: the line after a restart says how the last run ended, with its last heartbeat, memory and the jobs running. |
| Fuel login fails with 401 | Client ID and secret may be swapped. Wait 5 minutes before retrying; repeated failures extend the lockout. |
| Fuel pull "empty 200" | Transient; the client retries. If it persists, run with `--probe` (see `fuelfinder.capture --help`). |
| National Highways planned pull incomplete | Rate limit: planned pulls take minutes by design. The job shows `complete: false` and keeps old data. |
| "routing engine unreachable" | Valhalla still building. `docker compose logs -f valhalla`; lower `WA_VALHALLA_THREADS` if it was killed for memory. |
| API returns 401 | Wrong or missing token. 503 means no token is configured. |
| Worker not running jobs | Heartbeat in Settings > System is stale: check the worker container and Redis reachability. |
| Pages fail to load now and then ("NetworkError"), or the charger or car drops | Look in the logs for `the event loop was blocked for … ms; running: …`: it names the request or job that held up its process. `GET /v1/status/memory` shows how often the api's loop was held up (`event_loop`). |
| The car's or charger bridge's readings stop | `docker compose ps wa-listeners` should be healthy; `docker compose logs wa-listeners` says which listeners started. If it is stopped, the api listens itself after 90 seconds and logs "no listeners service". |
| The api or worker uses a lot of memory | The worker: ask the assistant `whats_wrong`, which says how fast it grows and which jobs add to it (`app/workermem.py`); it restarts itself between jobs above `WA_WORKER_MAX_MB` (1500; 0 never). The api: `GET /v1/status/memory`, a day apart: whatever object type grew is what fills it. Containers run with `MALLOC_ARENA_MAX=2` (the image sets it). |

## Switches

`WA_NH_POLL_ENABLED`, `WA_FUEL_POLL_ENABLED`, `WA_NAPTAN_POLL_ENABLED`, `WA_FLOOD_POLL_ENABLED`, `WA_CODEPOINT_POLL_ENABLED`, `WA_NH_CAPTURE_ENABLED`, `WA_NH_LIVE_INTERVAL_MIN`,
`WA_NH_PLANNED_INTERVAL_HOURS`, `WA_FUEL_PRICE_INTERVAL_MIN`: set in `.env`, then `up -d`.

## Moving to the bundled Redis (one time)

Older installs pointed `WA_REDIS_URL` at an existing Redis with no password. To use the stack's own,
password-protected Redis:

1. `bash scripts/init-secrets.sh` (creates `redis_password.txt`; it never overwrites existing files).
2. Delete the `WA_REDIS_URL=` line from `.env`: `sed -i '/^WA_REDIS_URL=/d' .env`
3. `bash scripts/deploy.sh`
4. Check Settings > System: the worker heartbeat should be fresh within a minute.

Nothing is lost: Redis only holds rate-limit counters, caches and the heartbeat, which rebuild themselves.
The old Redis is no longer used by this app; stop it if nothing else needs it.

## Comfort tests

Three layers, so a bad update is caught before it reaches you:

- **CI `stack` job** (every push and pull request): brings up the real stack on PostGIS with throwaway
  secrets, runs the migrations, hits every page and every GET endpoint, takes the latest migration down and
  up, does a backup, delete and restore, and opens each page in a browser. Run it yourself on a clean
  checkout with `bash scripts/ci-stack.sh` (needs Docker; refuses to run if a `.env` exists).
- **Release gate and automatic merging** both require `stack` to be green, alongside `test`, `secrets`
  and `image`.
- **After every deploy**, `scripts/deploy.sh` runs `docker compose exec -T api python -m app.smoke`. It is
  read-only: every page returns a complete HTML page, the API refuses a missing or wrong token, the worker
  heartbeat is alive, and no GET endpoint returns a 500. A feature without its key (events, pollen) is fine
  if it says so with a 503 and a reason. Run it any time; add `--seed` only on a test copy, as it saves
  and removes a test place.

## Run the tests on the server (optional)

`scripts/setup.sh` offers a test runner (`docker-compose.tests.yml`). It exists so tests can run with the real
PostGIS, Redis and an SMB share on the server, next to World Assistant, rather than only in CI.

- `scripts/run-tests.sh` runs ruff and the whole suite; `scripts/run-tests.sh tests/test_pollen.py -k route` runs
  part of it; `scripts/run-tests.sh shell` opens a shell in the runner; `scripts/run-tests.sh node` runs the
  supermarket service's tests.
- It is a separate compose project (`wa-tests`) behind the `tests` profile, so `docker compose up`, `deploy.sh` and
  the automatic updater never start it. The database lives in memory and is removed when the run ends.
- It holds none of your keys or secrets and has no route out of its own network: the suite uses fakes for every outside
  service. It reads the source from the checkout, mounted read-only. The runner image is built on the server on the
  first run (about a minute) and rebuilt only when `requirements*.lock` changes.
- Installed in the runner: PostgreSQL client, Samba, shellcheck, git, bash, curl, Node and npm.
- **A result to read afterwards.** `scripts/run-tests.sh --record` also writes `.test-results/latest.txt` in the project
  folder (not in git; the last ten runs are kept): PASSED or FAILED, the version, the time, then the end of the output.
  Put `WA_TESTS_AFTER_DEPLOY=1` in `.env` and `scripts/deploy.sh` starts it in the background after every update that
  passes its own checks, so each release has a test result on the server a few minutes later. It never decides whether
  an update is kept. Share only the project folder (read-only is enough) to read it from another machine; the data
  folder holds your secrets and is not needed.

## Automatic updates (optional, off by default)

Two repository variables (GitHub > Settings > Secrets and variables > Actions > Variables) control this:

- `AUTO_UPDATES` = `true` turns on the daily checks and the automatic merging of safe updates.
- `AUTO_RELEASE` = `true` (only on top of `AUTO_UPDATES`) also releases the next patch version by itself.
  Leave it unset to keep releasing by hand.

Delete a variable, or set anything else, to turn that part off.

When `AUTO_UPDATES` is on, the **Automatic updates** workflow runs daily, and also after Dependabot's pull
requests finish CI:

1. It merges open Dependabot pull requests that have passed CI **and** are safe: patch updates of Python
   libraries, Docker base images and compose images, and minor updates of Python libraries. Major updates
   are left for you, and so is anything that holds your data (Postgres/PostGIS: a new major version needs a
   dump and restore). Docker and compose images are judged by their version numbers: only a patch-level
   change is merged. GitHub Actions updates are left for you too (the built-in token may not change
   workflow files), so merge those from the pull request.
2. After a merge it runs CI on `main`, so a bad update shows up as a red build.
3. It checks whether the Python base image has changed since the last release (each release records it in
   its notes), which catches security patches that keep the same tag. If it has, it opens a GitHub issue
   ("release when ready") once, and you release when you choose.
4. With `AUTO_RELEASE` on, it instead waits for CI and releases the next patch version through the normal
   gate. A red CI means no release.

Dependabot checks daily for the Dockerfile, compose images and GitHub Actions, and weekly for the other images and the
supermarket service. It cannot read two things, which are raised by hand: the Python lock files (`uv pip compile --upgrade`,
the exact command is at the top of each) and compose images whose version is in a `${WA_..._TAG:-...}`.

Your server is not changed by any of this. A release is a new signed image; you pick it up with
`bash scripts/deploy.sh`, which also pulls the latest Redis, Postgres, OpenBao and base images each time.
Merged updates go to `main` without a human reading them, so a bad update shows up as a red CI on `main`
(GitHub emails you); nothing reaches your server until you deploy.

## Automatic updates on this server (optional, off by default)

The section above keeps GitHub up to date. This one updates the server itself, from the **Automatic
updates** switch and the **Update now** button on the Settings page (`/settings`, Updates tab). The api
cannot restart containers, so both are only stored requests. The **updater** container (`wa-updater`) acts on
them: every night at 04:00 when the switch is on, and within a minute of Update now (whether the switch is on or
off). Both run `scripts/auto-deploy.sh`.

The same page has **Check for updates** (the updater pulls the newest release without installing it and shows what
changed since the one running, from the release's change log: read from the release tag when this folder is a git
checkout, else from the image, which carries `CHANGELOG.md` from 0.82 on) and a checklist that ticks off each step of
an update, a check or a restore as the updater does it. Each is a stored request the updater picks up within a minute,
like Update now; `bash scripts/auto-deploy.sh --check` and `--restore <backup>` do the same by hand.

The update:

1. pulls the newest release image and stops if it is not newer than what runs now (it never goes back);
2. verifies the release signature (cosign, keyless, from this repository's release workflow) and refuses
   to install if it cannot;
3. refuses if the release needs newer compose files than this folder has (see below);
4. takes a backup, then runs `scripts/deploy.sh`, which updates **in stages, with no gap** (below);
5. reports the outcome (updated, already up to date, not applied and why, rolled back, needs attention)
   on the Settings page;
6. once it is up, starts the **live check** in the background (`scripts/live-check.sh`): every outside source
   World Assistant uses, and its own endpoints for home, asked live, into `WA_DATA_DIR/live-checks/latest.txt`
   (the last ten are kept). It is a record to read, never a reason to roll back, since other people's services
   are down sometimes. `WA_LIVE_CHECK=0` turns it off; `bash scripts/live-check.sh` runs it by hand;
7. removes release images older than the one before (that one stays, to go back to);
8. at night only: pulls the newest build of each other container's image within the version its compose file names
   (`scripts/deploy.sh --infra`): Tailscale follows `stable`, Caddy its 2.11 line, and ntfy, Valkey and the other pinned ones
   move when a World Assistant release raises their version. Only containers with a newer image restart, briefly, at 04:00.

It only installs **released** versions, so a release (yours, or `AUTO_RELEASE`) is still what puts a
change on your server.

### Staged updates (no gap)

Every request reaches World Assistant through its front door, `wa-proxy` (Caddy; it holds the published port, and
Tailscale and Traefik point at it too). An update (`scripts/rollout.sh`, about 13 minutes):

1. runs the new version's database changes. They only ever add ([migrations.md](migrations.md)), so the running
   version carries on;
2. starts the new version beside the running one. It must become healthy and pass the page and endpoint check
   before it sees a request;
3. **trial:** one request in five goes to it for 2 minutes (`WA_CANARY_S`). A server error, or it falling ill,
   sends everything back;
4. every request goes to it, while the old version stands by for 10 minutes (`WA_KEEP_S`), watched the same way.
   Going back is one switch at the front door, with nothing restarted;
5. the new worker starts beside the old one, which finishes its running jobs (up to 2 minutes) before it stops,
   and the api service itself is replaced and takes the requests back.

If the new version fails a check at any point up to step 5, the old one has answered every request throughout and
keeps running. The update reports "rolled back", and the database keeps what the new version added, which the old
one ignores. Nothing needs restoring.

The first update to the version with the front door replaces everything at once, as before (a minute's gap), and
so does `bash scripts/deploy.sh --classic`. If that kind of update fails its checks, the job undoes any database
change with the new version's own migrations and starts the previous version again.

**Compose files.** A release image carries the app, not `docker-compose.yml` or the scripts. If this
folder is a git checkout ([below](#updating-the-server-from-github)), the job moves the folder to the
release's tag together with the image, and back again if it has to roll back, so those files always match.
If it is not a checkout, and a release needs newer files (`COMPOSE_REVISION` in the repository is higher
than in your folder), the job refuses and says so on the Settings page; update the folder and run
`bash scripts/deploy.sh` once.

### The updater container

`scripts/deploy.sh` starts it. On the first run it adds two lines to `.env`: `COMPOSE_PROFILES=updater` and
`WA_PROJECT_DIR` (this folder's path). It replaces the User Scripts this runbook used to set up.

- **What it can do:** it drives Docker through the server's Docker socket, which is full control of the server.
  So it publishes no port and only talks to World Assistant on the stack's own network. It installs only releases
  whose signature checks out, and only runs the scripts in this folder.
- **Logging in:** it pulls the private image with the server's own login (`docker login ghcr.io`, once; see "Run a
  released image"), read from `/root/.docker` (`WA_DOCKER_CONFIG` if yours is elsewhere).
- **Log:** `auto-deploy.log` in the data folder, as before.
- **Moving the nightly run:** Admin → Modules → System → Updates → Automatic updates, "Every night at" (else `WA_UPDATE_AT=HH:MM`
  in `.env`, else 04:00). Pick a time outside your cheap charging hours.
- **Waiting while the car charges** (on by default): the nightly run asks Home Assistant for `sensor.wa_charger_status`
  (World Assistant's car package); while it says Charging the run waits, reports "Waiting" on the Settings page, and
  is tried again every 10 minutes for three hours from the nightly time, then left for the next night. A restart
  while the car charges can make the charging plan stop and start the charge. Update now never waits. If Home
  Assistant cannot be asked, the run goes ahead.
- **Turning it off:** `WA_UPDATER=off` in `.env`, remove `updater` from `COMPOSE_PROFILES`, then
  `docker compose rm -sf wa-updater`. A User Script can then run `bash scripts/auto-deploy.sh` (nightly) and
  `bash scripts/auto-deploy.sh --if-requested` (every minute) instead.
- **Old User Scripts:** delete `world-assistant-update` (and `world-assistant-update-now`, if you made it) under
  Settings > User Scripts. Left in place they do no harm: only one update runs at a time, and the second finds
  nothing to do.

To try it without changing anything: `docker compose exec wa-updater bash scripts/auto-deploy.sh --dry-run`.

A press of Update now can be cancelled until the updater picks it up. If a run dies without reporting, the press is
dropped after 45 minutes, so the button does not stay stuck. If the previous version will not start, the job
stops and the Settings page names the backup to restore ([backup.md](backup.md)); nothing else is touched.

## Updating the server from GitHub

The project folder on the server is a git checkout of the repository, so nothing is copied by hand:

```bash
cd /mnt/user/projects/world-assistant
bash scripts/sync.sh --deploy          # newest main, then deploy
bash scripts/sync.sh v0.6.0 --deploy   # a particular release
```

`.env`, secrets and data are not in the repository and are never touched. Do not edit tracked files on the
server: syncing replaces them.

### One-time setup

1. **Only while the repository is private** (skip to step 3 once it is public): create a read-only token. On GitHub: your profile picture > Settings > Developer settings > Personal
   access tokens > Fine-grained tokens > Generate new token. Name it `world-assistant-server`, set an
   expiry (a year; put a reminder in your calendar), **Repository access: Only select repositories** and
   choose `World-assistant`, then under Repository permissions set **Contents: Read-only**. Generate it and
   keep the page open.
2. On the server, save it without it appearing on screen or in your shell history:
   ```bash
   read -rs -p "Paste the token, then press Enter: " T; echo
   printf '%s' "$T" > /mnt/user/appdata/world-assistant/secrets/github_token.txt
   chmod 600 /mnt/user/appdata/world-assistant/secrets/github_token.txt; unset T
   ```
3. Turn the folder into a checkout (it keeps a tar copy of the folder first):
   ```bash
   cd /mnt/user/projects/world-assistant && bash scripts/git-setup.sh
   ```
   Unraid has no `git` of its own; the scripts use the `alpine/git` container instead (pulled
   automatically), or the `git` from the NerdTools plugin if you have installed it.

When the token expires, create a new one and repeat step 2.
