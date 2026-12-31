# Security

This runs on a home network. The aim is: nothing on it is reachable from outside the home network without a
token, no secret is ever in the repository or the image, and what runs is exactly what CI built.

## Access

- From **outside the home network**, `/v1/*` requires `Authorization: Bearer <token>`; the token is compared in
  constant time. If no token is configured the API refuses everything (503) rather than running open.
- From the **home network**, the pages and the API need no token (`WA_LOCAL_NO_TOKEN=false` turns that off). Once an
  administrator has been recognised by their Tailscale login, that is **read only**: a change needs the login or a token
  ([who may only look](menu.md)).
  A request counts as local only when all of these hold ([app/localnet.py](../app/localnet.py)):
  - it came straight from a private, loopback, link-local or Tailscale (100.64.0.0/10) address, with no
    `Forwarded`, `X-Forwarded-*` or `X-Real-IP` header. Anything through a reverse proxy is treated as the
    internet, because the proxy may be relaying it. The stack's own front door (`wa-proxy`) is the exception: it
    reports who connected to it and which forwarding headers the request arrived with, and the api believes that
    only from the front door's own address, so these rules apply to the real client;
  - the host asked for is an IP address, `localhost`, a single-label name (`nas`), a home-network name (`.lan`,
    `.local`, `.home`, `.home.arpa`, `.internal`, `.localdomain`, `.ts.net`) or one listed in `WA_LOCAL_HOSTS`.
    This stops another website from re-pointing its own name at this server (DNS rebinding) and reading it;
  - a change (anything but GET, HEAD, OPTIONS) comes from this server's own pages: if the browser sends an
    `Origin` it must be this host, and `Sec-Fetch-Site` must not be cross-site. So a website you visit cannot
    make your browser change anything here.
- **Over Tailscale** (`docker-compose.tailscale.yml`), requests arrive through the Tailscale container, so they are
  never "local". A page's own fetches are let in without the token when they come through that container (the
  app looks up its address by name), carry Tailscale's signed-in user header, and are marked `Sec-Fetch-Site:
  same-origin` by the browser. Siri Shortcuts, MCP clients and scripts do not send that, so they need the token
  ([tailscale.md](tailscale.md)). `WA_TAILNET_WEB_NO_TOKEN=false` makes the pages ask too.
- **Keys saved from Settings** go to their own folder (`WA_DATA_DIR/keys`, mode 600, mounted at `/keys`), never
  the secrets folder. Only the data sources' keys can be written there, not the API token, passwords or vault
  logins, and the API never returns a key, only whether one is set. A saved key wins over the secret file;
  Forget falls back to it.
- **The Graph page's Cypher** is read-only three ways: writing or outward-reaching clauses (CREATE, MERGE, SET,
  DELETE, LOAD CSV, CALL ...) are refused before sending, the Neo4j session is opened in read mode, and each
  query has a time limit and a cap on results.
- The pages are static shells that hold no data. None shows a box for the token; `/signin` is the one place to type it.
- The Home Assistant page (`/ha`) can show the API token so it can go into Home Assistant's `secrets.yaml`.
  Anyone who can use the API can already see it there; with local access on, that means anyone on your home
  network. Turn `WA_LOCAL_NO_TOKEN` off if people you do not trust share that network.
- There is no TLS in the app. Reach it over a private network (for example Tailscale) or put a
  reverse proxy with TLS in front. **Do not expose the port to the internet**: with port forwarding, Docker can
  hand an outside connection to the app from its own gateway address, which is private, and it would be let in.
- The bundled MQTT broker (`docker-compose.mqtt.yml`) has anonymous access off and a generated password. Its port
  is published to the LAN for Home Assistant; do not forward it to the internet.

## Secrets

- Secrets are files (`/run/secrets/*`) mounted from a directory outside the project folder. They
  are not environment variables, so they do not show up in `docker inspect` or process listings.
- `scripts/init-secrets.sh` generates the database password and API token. Upstream keys are
  entered by hand.
- After changing a secret file, recreate the containers so they see the new file.
- All secrets are looked up in one place (`app/secretstore.py`), and can optionally come from a key
  vault instead. See [secrets.md](secrets.md). `python -m app.secretsctl check` shows where each one
  comes from and never prints a value.
- Never paste keys into chat, issues or commits. `.gitignore` excludes `secrets/` and `.env`, and
  gitleaks scans every push.

## Containers

- The image is built in two stages; the final image holds only the virtualenv and the app.
- Runs as a non-root user (uid 10001) with no shell, with **all capabilities dropped and no way to gain privileges**
  (`no-new-privileges`), in the base compose file: every World Assistant container, by default. The updater cannot gain
  privileges either. `docker-compose.hardened.yml` adds a read-only root filesystem (with `/tmp` on a volume, as the
  large map and register downloads unpack there) and a process limit.
- Standing rule for every app (World Assistant, Tariff Compare, Revision Assistant): containers run as an ordinary user,
  drop every capability they do not need, cannot gain privileges, and are read-only where they can be. Rootless Docker and
  user-namespace remapping are not used: Unraid does not support them, and the gain over this is small.
- Valhalla publishes no port; only stack containers can reach it.
- The updater (`wa-updater`) has the server's Docker socket, which is full control of the server, so it can update
  the stack. It publishes no port, accepts no requests, and acts only on two stored requests (the nightly switch and
  Update now), whose only effect is to install the newest **signed** release. `WA_UPDATER=off` leaves it out
  ([runbook](runbook.md#the-updater-container)).
- The front door (`wa-proxy`) holds the published port. The api believes its `X-WA-Peer` and `X-WA-Hops` headers
  (who connected, and which forwarding headers the request arrived with) only when the connection comes from that
  container. So the home-network and tailnet rules apply to the real client, and a client cannot claim to be at home.

## Logs leaving the server

Nothing is sent anywhere by default. When the Logs page sends the logs to a syslog server, they include postcodes,
addresses, device names and the errors of outside services. The provided server (`wa-logs`) is reached inside the
stack and on 127.0.0.1 only. Switching the other containers' logs on or off is done by the updater, which changes only
`COMPOSE_FILE` in `.env` (adding or removing `docker-compose.logging.yml`, nothing else) and restarts those containers. For a server of your own on another machine, use TCP or TLS on your own network; UDP and
TCP are not encrypted.

## Supply chain

| Control | Where |
|---------|-------|
| Dependencies pinned with hashes; install refuses anything else | `requirements.lock`, `pip --require-hashes` |
| Base image pinned to an exact digest per release, recorded in provenance | `release.yml` |
| Actions pinned to commit SHAs | all workflows |
| SBOMs in SPDX and CycloneDX, attached to the image and the GitHub release | `release.yml` |
| Keyless image signature and attestations (Sigstore) | `release.yml` |
| Build provenance attestation | `release.yml` |
| Image vulnerability scan on release and weekly | Trivy |
| Secret scanning on every push | gitleaks |
| Code scanning (CodeQL) and dependency review | GitHub's default CodeQL set-up scans every pull request ([settings](repo-settings.md)); `codeql.yml` is there for a repository that cannot use it (`ENABLE_CODEQL=true`). Dependency review runs on every pull request. |
| GitHub build-provenance attestation | Off until you set the repository variable `ENABLE_GH_ATTESTATIONS=true`; GitHub only stores it for public repositories (or paid plans). The cosign signature and SBOM attestations are produced either way. |
| Release gate | A release is refused unless the commit is the tip of `main`, the version is new and CI (`test`, `secrets`, `image`, `stack`, `rollout`) has passed on it. No override. |
| Automated update PRs | Dependabot, daily. Optionally merged automatically when safe (see below). |
| Whole-stack check | CI starts the real stack on PostGIS and requests every page and endpoint on every push, and the same read-only check runs after every deploy. |

Verify a release before deploying it. Each release's notes contain the exact command for that image; it
looks like this (use the repository name exactly as it appears there; it is case-sensitive, and the automatic
update job matches it case-insensitively):

```bash
cosign verify ghcr.io/rpearson-dot/world-assistant@sha256:<digest> \
  --certificate-identity-regexp 'https://github.com/rpearson-dot/world-assistant/.github/workflows/release.yml@.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com
```

## Automatic updates: what is trusted

Both are opt-in and off by default.

- **GitHub side (`AUTO_UPDATES`):** the workflow merges only Dependabot pull requests that have passed CI and
  are safe: patch updates of Python libraries and container images, and minor updates of Python libraries.
  Never a major version, never GitHub Actions (the built-in token cannot change workflows), never a database
  image. It cannot release unless you also set `AUTO_RELEASE`.
- **Server side (the switch on Settings (`/settings`)):** the api cannot restart containers; the switch is a stored flag.
  The updater container (nightly, or on Update now) installs only a **release image whose signature verifies
  against this repository's release workflow**; otherwise it refuses. It takes a backup first, and the new version takes requests only after
  passing its checks and a trial, with the previous version ready to take them back. Its GitHub token is read-only (Contents: read) and lives in
  a file outside the project folder, handed to git through the environment so it is not in process lists or
  `.git/config`. Anyone who can push to `main` and run the release workflow can change what your server
  installs, so keep two-factor authentication on the GitHub account and review who has write access.

## Known gaps

- Redis is part of the stack, has no published port and needs the `redis_password` secret. A Redis you
  point `WA_REDIS_URL` at yourself is only as safe as you make it.
- No per-person accounts: on the home network, no token at all (above). From outside it, each client can have its own
  token with only the access it needs (Admin → Modules → System → Clients: read only, read and ask the assistant, or
  everything, optionally only some paths), revocable on its own; the main token still opens everything. Every change
  made through the API, and every refused token, is in the audit log (Logs, From: Changes made), kept 400 days.
- The database holds your places (including home). Back it up somewhere private and treat dumps
  as sensitive. Never put real coordinates or addresses in issues, pull requests or test fixtures.
- The dependency lock covers x86-64 Linux wheels only.
