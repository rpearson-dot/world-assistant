#!/usr/bin/env bash
# First-time setup, asked as questions. Safe to re-run: press Enter to keep what is there.
#
#   bash scripts/setup.sh              asks, writes .env and the secret files, then starts the stack
#   bash scripts/setup.sh --no-start   only writes the files
#
# It never prints a key, and keys are typed without echo. Everything it writes can also be edited by hand
# afterwards: .env (settings) and the files in the secrets folder (one key per file).
set -euo pipefail
cd "$(dirname "$0")/.."

START=1
[ "${1:-}" = "--no-start" ] && START=0

say() { printf '%s\n' "$*"; }
hr() { printf '\n== %s\n' "$*"; }

# ask "question" "default" -> the answer (the default on Enter)
ask() {
  local ans=""
  if [ -n "$2" ]; then read -r -p "$1 [$2]: " ans || true; else read -r -p "$1: " ans || true; fi
  printf '%s' "${ans:-$2}"
}

# secret_ask "question" -> what was typed (no echo); empty means keep
secret_ask() {
  local ans=""
  read -r -s -p "$1: " ans || true
  printf '\n' >&2
  printf '%s' "$ans"
}

# env_get KEY -> its value in .env ("" if unset or commented out)
# On Unraid, /mnt/user/... is a merged (FUSE) view of the disks, where SQLite can be corrupted. When the folder lives
# on exactly one pool, give its direct path (/mnt/<pool>/...): the same files, without the merge layer.
direct_path() {
  mnt="${WA_MNT:-/mnt}"  # (tests point this elsewhere)
  case "$1" in "$mnt"/user/*) ;; *) printf '%s' "$1"; return ;; esac
  rest="${1#"$mnt"/user/}"; hits=""
  for m in "$mnt"/*/; do
    m="${m%/}"; case "${m##*/}" in user|user0|disks|remotes|addons|rootshare) continue ;; esac
    [ -e "$m/$rest" ] && hits="$hits $m/$rest"
  done
  set -- $hits
  if [ "$#" = 1 ]; then printf '%s' "$1"; else printf '%s' "$mnt/user/$rest"; fi
}
env_get() { if [ -f .env ]; then sed -n "s/^$1=//p" .env | tail -n 1; fi; }

# env_or KEY DEFAULT -> its value in .env, or DEFAULT
env_or() {
  local v
  v="$(env_get "$1")"
  printf '%s' "${v:-$2}"
}

# env_set KEY VALUE: replaces the live line (the last, as compose reads it), else the commented-out example,
# else appends
env_set() {
  local tmp live
  tmp="$(mktemp)"
  live="$(grep -c "^$1=" .env || true)"
  awk -v k="$1" -v v="$2" -v live="$live" '
    BEGIN { seen = 0; done = 0 }
    live > 0 && $0 ~ "^" k "=" { seen++; if (seen == live) { print k "=" v; done = 1 } ; next }
    live == 0 && !done && $0 ~ "^# ?" k "=" { print k "=" v; done = 1; next }
    { print }
    END { if (!done) print k "=" v }
  ' .env > "$tmp"
  cat "$tmp" > .env
  rm -f "$tmp"
}

hr "World Assistant setup"
if [ ! -f .env ]; then
  cp .env.example .env
  say "Created .env from .env.example."
else
  say "Using your existing .env (Enter keeps each current value)."
fi

hr "Where things live"
data="$(ask "Folder for the database and backups" "$(env_or WA_DATA_DIR ./data)")"
secrets="$(ask "Folder for the keys (keep it private)" "$(env_or WA_SECRETS_DIR ./secrets)")"
port="$(ask "Port for the web pages" "$(env_or WA_API_PORT 8010)")"
env_set WA_DATA_DIR "$data"
env_set WA_SECRETS_DIR "$secrets"
env_set WA_API_PORT "$port"
# A new install starts on PostgreSQL 18; one with a database already in "$data/pgdata" stays on 16 until
# scripts/pg-upgrade.sh moves it (a new major version cannot open the old one's folder).
if [ -z "$(env_get WA_PG_TAG)" ] && [ -z "$(ls -A "$data/pgdata" 2>/dev/null)" ]; then
  env_set WA_PG_TAG 18-3.6
  env_set WA_PG_DIR pg18
  env_set WA_PG_MOUNT /var/lib/postgresql
fi
mkdir -p "$data/backups"
# The app runs as uid 10001 and writes backups here (as scripts/deploy.sh sets it up).
chown 10001:10001 "$data/backups" 2>/dev/null || chmod 777 "$data/backups"
chmod 770 "$data/backups" 2>/dev/null || true
# Keys saved from the Settings page in the browser live here; the app writes them.
mkdir -p "$data/keys"
chown 10001:10001 "$data/keys" 2>/dev/null || chmod 777 "$data/keys"
chmod 700 "$data/keys" 2>/dev/null || true
# The supermarket service's retailer logins (docker-compose.supermarket.yml); it runs as uid 10001 too.
mkdir -p "$data/supermarket"
chown 10001:10001 "$data/supermarket" 2>/dev/null || chmod 777 "$data/supermarket"
chmod 700 "$data/supermarket" 2>/dev/null || true

hr "Home Assistant and MQTT"
host_now="$(env_get WA_MQTT_HOST)"
case "$host_now" in
  wa-mqtt) choice_now=2 ;;
  "") choice_now=3 ;;
  *) choice_now=1 ;;
esac
say "An MQTT broker carries World Assistant's sensors to Home Assistant. A car's OVMS module and a charger on ocpp2mqtt need one too."
say "  1) I already have a broker (Home Assistant's Mosquitto add-on, or your own container)"
say "  2) Run a broker here"
say "  3) No broker for now (you can add one later on the MQTT page)"
mq="$(ask "Choose 1, 2 or 3" "$choice_now")"
files="$(env_or COMPOSE_FILE docker-compose.yml)"
# keep any other overlays (vault, graph, traefik); the broker and routing ones are decided below
files="$(printf '%s' "$files" | tr ':' '\n' | grep -v -e '^docker-compose.mqtt.yml$' -e '^docker-compose.routing.yml$' \
  -e '^docker-compose.graph.yml$' -e '^docker-compose.tailscale.yml$' -e '^docker-compose.kitchenowl.yml$' \
  -e '^docker-compose.supermarket.yml$' -e '^docker-compose.pocketid.yml$' -e '^docker-compose.tests.yml$' \
  -e '^docker-compose.ollama.yml$' -e '^docker-compose.paperless.yml$' -e '^docker-compose.scanner.yml$' \
  -e '^docker-compose.offsite.yml$' | paste -sd: - || true)"
files="${files:-docker-compose.yml}"
case "$mq" in
  1)
    mhost="$(ask "Broker address (an IP; container names do not resolve across Docker networks)" "$([ "$host_now" = wa-mqtt ] || printf '%s' "$host_now")")"
    env_set WA_MQTT_HOST "$mhost"
    env_set WA_MQTT_PORT "$(ask "Broker port" "$(env_or WA_MQTT_PORT 1883)")"
    env_set WA_MQTT_USER "$(ask "Broker user (empty if none)" "$(env_get WA_MQTT_USER)")"
    ;;
  2)
    env_set WA_MQTT_HOST wa-mqtt
    env_set WA_MQTT_USER wa
    env_set WA_MQTT_PUBLISH_PORT "$(ask "Port Home Assistant connects to" "$(env_or WA_MQTT_PUBLISH_PORT 1883)")"
    files="$files:docker-compose.mqtt.yml"
    ;;
  *)
    env_set WA_MQTT_HOST ""
    ;;
esac

hr "Road routing (optional)"
has_routing=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.routing.yml:*) has_routing=y ;; esac
say "Valhalla turns your trips into real road routes, so closures, fuel and conditions follow them."
say "It downloads about 2 GB and builds for a while the first time."
routing="$(ask "Add it? (y/n)" "$has_routing")"
case "$routing" in y|Y|yes) files="$files:docker-compose.routing.yml" ;; esac

hr "Knowledge graph (optional)"
has_graph=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.graph.yml:*) has_graph=y ;; esac
say "Neo4j holds how your places, trips, roads and stations connect: the Graph page and the assistant use it."
say "It needs about 1 GB of memory."
graphq="$(ask "Add it? (y/n)" "$has_graph")"
case "$graphq" in
  y|Y|yes) files="$files:docker-compose.graph.yml"; env_set WA_GRAPH_ENABLED true ;;
  *) env_set WA_GRAPH_ENABLED false ;;
esac

hr "Test runner (optional)"
has_tests=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.tests.yml:*) has_tests=y ;; esac
say "Adds scripts/run-tests.sh: runs the test suite on this server in throwaway containers (PostGIS, Redis, an SMB share)."
say "It never starts with the app and holds none of your keys. It needs about 2 GB of memory while it runs."
testsq="$(ask "Add it? (y/n)" "$has_tests")"
case "$testsq" in y|Y|yes) files="$files:docker-compose.tests.yml" ;; esac

hr "Tailscale (optional)"
has_ts=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.tailscale.yml:*) has_ts=y ;; esac
say "Puts World Assistant on your tailnet with HTTPS, for your phone, Siri Shortcuts and AI assistants anywhere."
say "First, in the Tailscale admin console: turn on MagicDNS and HTTPS certificates, and create an auth key."
tsq="$(ask "Add it? (y/n)" "$has_ts")"
case "$tsq" in y|Y|yes) files="$files:docker-compose.tailscale.yml" ;; esac

hr "Shopping (optional)"
has_ko=n; has_sm=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.kitchenowl.yml:*) has_ko=y ;; esac
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.supermarket.yml:*) has_sm=y ;; esac
say "KitchenOwl: the family's shopping list, in its own app, on your tailnet (docs/shopping.md)."
say "It gets its own Tailscale device, so it needs a second auth key and your tailnet's name."
koq="$(ask "Add KitchenOwl? (y/n)" "$has_ko")"
case "$koq" in
  y|Y|yes)
    files="$files:docker-compose.kitchenowl.yml"
    env_set WA_TAILNET "$(ask "Your tailnet's DNS name (Tailscale admin console > DNS), e.g. tail1234.ts.net" "$(env_get WA_TAILNET)")" ;;
esac
say "Pricing the list at Sainsbury's and Ocado (unofficial, personal use; it can break when they change their sites)."
smq="$(ask "Add the supermarket service? (y/n)" "$has_sm")"
case "$smq" in y|Y|yes) files="$files:docker-compose.supermarket.yml" ;; esac

hr "Sign-in service (optional, on trial)"
has_pid=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.pocketid.yml:*) has_pid=y ;; esac
say "Pocket ID: sign in with a passkey, on its own tailnet address (docs/pocket-id.md). On trial: it grants nothing yet."
say "It gets its own Tailscale device, so it needs another auth key and your tailnet's name."
pidq="$(ask "Add Pocket ID? (y/n)" "$has_pid")"
case "$pidq" in
  y|Y|yes)
    files="$files:docker-compose.pocketid.yml"
    env_set WA_TAILNET "$(ask "Your tailnet's DNS name (Tailscale admin console > DNS), e.g. tail1234.ts.net" "$(env_get WA_TAILNET)")"
    # Its SQLite database: on a pool's own path where there is one, owned by the user Pocket ID runs as (65532).
    mkdir -p "$data/pocket-id"
    pdir="$(env_or WA_POCKETID_DATA_DIR "$(direct_path "$(cd "$data" && pwd)/pocket-id")")"
    case "$pdir" in /mnt/user/*) say "Pocket ID's database stays on $pdir (it is on more than one disk); SQLite is safer on a single pool." ;; esac
    env_set WA_POCKETID_DATA_DIR "$pdir"
    mkdir -p "$pdir"
    chown -R 65532:65532 "$pdir" 2>/dev/null || say "Could not give $pdir to user 65532: run  chown -R 65532:65532 $pdir  as root." ;;
esac
hr "A model for the shared inbox (optional)"
has_ol=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.ollama.yml:*) has_ol=y ;; esac
say "The shared inbox can use a model to read school letters and newsletters (docs/inbox.md). If you already run one"
say "(Ollama, LM Studio) or will use Claude's API, say n and choose it on the Inbox page. Otherwise World Assistant can"
say "run Ollama itself, on the CPU, with no route out: about 3 GB of memory while reading, and a 2 GB download."
olq="$(ask "Add Ollama? (y/n)" "$has_ol")"
case "$olq" in
  y|Y|yes)
    files="$files:docker-compose.ollama.yml"
    # The models are chosen on the Inbox page (Set up, "The bundled Ollama's models"); a first install starts with phi4-mini.
    env_set WA_OLLAMA_MODEL "$(env_or WA_OLLAMA_MODEL phi4-mini)"
    say "It starts with phi4-mini (MIT licence). Choose other models, and a vision model for hard-to-read pages, on the"
    say "Inbox page (Set up, The bundled Ollama's models): they are downloaded and checked there."
    mkdir -p "$data/ollama"
    odir="$(env_or WA_OLLAMA_DATA_DIR "$(direct_path "$(cd "$data" && pwd)/ollama")")"
    env_set WA_OLLAMA_DATA_DIR "$odir"
    mkdir -p "$odir"
    chown -R 10001:10001 "$odir" 2>/dev/null || say "Could not give $odir to user 10001: run  chown -R 10001:10001 $odir  as root." ;;
esac

hr "Post and records (optional)"
has_pl=n; has_sc=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.paperless.yml:*) has_pl=y ;; esac
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.scanner.yml:*) has_sc=y ;; esac
say "An archive (Paperless-ngx) for the letters and emails you file from the inbox: searchable, on your tailnet, with"
say "each kept until its review date (docs/records.md). It gets its own Tailscale device (another auth key and your"
say "tailnet's name) and uses about 2 GB of memory while it reads a document."
plq="$(ask "Add the archive? (y/n)" "$has_pl")"
case "$plq" in
  y|Y|yes)
    files="$files:docker-compose.paperless.yml"
    env_set WA_TAILNET "$(ask "Your tailnet's DNS name (Tailscale admin console > DNS), e.g. tail1234.ts.net" "$(env_get WA_TAILNET)")"
    # Its database (SQLite): on a pool's own path where there is one. The documents can live anywhere (a share, say).
    mkdir -p "$data/paperless/data" "$data/paperless/media" "$data/paperless/consume" "$data/paperless/export"
    pldata="$(env_or WA_PAPERLESS_DATA_DIR "$(direct_path "$(cd "$data" && pwd)/paperless/data")")"
    env_set WA_PAPERLESS_DATA_DIR "$pldata"
    plmedia="$(ask "Where to keep the documents themselves" "$(env_or WA_PAPERLESS_MEDIA_DIR "$(cd "$data" && pwd)/paperless/media")")"
    env_set WA_PAPERLESS_MEDIA_DIR "$plmedia"
    for d in "$pldata" "$plmedia" "$data/paperless/consume" "$data/paperless/export"; do
      mkdir -p "$d"
      chown -R 10001:10001 "$d" 2>/dev/null || say "Could not give $d to user 10001: run  chown -R 10001:10001 $d  as root."
    done
    case ":$files:" in
      *:docker-compose.pocketid.yml:*)
        oidc_file="$secrets/paperless_oidc.txt"
        has_plo=n; grep -q '"openid_connect"' "$oidc_file" 2>/dev/null && has_plo=y
        tn="$(env_get WA_TAILNET)"
        say "People can sign in to the archive with Pocket ID. In Pocket ID (admin, OIDC Clients), add a client named"
        say "Paperless with this callback URL, then give its client ID and secret here:"
        say "  https://$(env_or WA_PAPERLESS_TAILSCALE_NAME paperless).$tn/accounts/oidc/pocketid/login/callback/"
        ploq="$(ask "Sign in to the archive with Pocket ID? (y/n)" "$has_plo")"
        case "$ploq" in
          y|Y|yes)
            old_id="$(sed -n 's/.*"client_id": *"\([^"]*\)".*/\1/p' "$oidc_file" 2>/dev/null || true)"
            while :; do
              plcid="$(ask "Pocket ID's client ID for Paperless" "$old_id")"
              case "$plcid" in
                ""|*[!A-Za-z0-9._-]*) say "That is not a client ID: letters, digits and . _ - only." ;;
                *) break ;;
              esac
            done ;;
        esac ;;
    esac ;;
esac
say "The scanner: World Assistant on your printer's panel (Scan > Computer (WSD)), so post you scan is read and filed."
scq="$(ask "Add it? (y/n)" "$has_sc")"
case "$scq" in
  y|Y|yes)
    files="$files:docker-compose.scanner.yml"
    say "Give the printer a fixed address on your router first; its network status sheet shows the address it has now."
    while :; do
      pr="$(ask "The printer's address" "$(env_get WA_SCAN_PRINTER)")"
      case "$pr" in
        ""|*[!A-Za-z0-9.:-]*) say "That is not an address: an IP like 192.168.1.30, or a name." ;;
        *) break ;;
      esac
    done
    env_set WA_SCAN_PRINTER "$pr"
    me="$(hostname -I 2>/dev/null | awk '{print $1}')"
    env_set WA_SCAN_HOST "$(ask "This server's address on your network (the printer sends scans to it)" "$(env_or WA_SCAN_HOST "$me")")"
    mkdir -p "$data/scans"
    chown -R 10001:10001 "$data/scans" 2>/dev/null || say "Could not give $data/scans to user 10001: run  chown -R 10001:10001 $data/scans  as root." ;;
esac

hr "Off-site backup (optional)"
has_off=n
case ":$(env_get COMPOSE_FILE):" in *:docker-compose.offsite.yml:*) has_off=y ;; esac
say "Encrypted, versioned copies of World Assistant's backups and the archive, to Microsoft OneDrive every night, and"
say "to a PC's shared folder whenever the PC is on (docs/backup.md). You need rclone on a computer with a browser, once."
offq="$(ask "Add the off-site backup? (y/n)" "$has_off")"
case "$offq" in
  y|Y|yes)
    files="$files:docker-compose.offsite.yml"
    for d in config cache status; do mkdir -p "$data/offsite/$d"; done
    chown -R 10001:10001 "$data/offsite" 2>/dev/null || say "Could not give $data/offsite to user 10001: run  chown -R 10001:10001 $data/offsite  as root."
    has_pc=n; [ -n "$(env_get WA_OFFSITE_PC_HOST)" ] && has_pc=y
    say "The PC: share a folder on its disk (right-click, Properties, Sharing), with a Windows account that may write to it."
    pcq="$(ask "Also copy to a PC's shared folder when it is on? (y/n)" "$has_pc")"
    case "$pcq" in
      y|Y|yes)
        while :; do
          pch="$(ask "The PC's address (a fixed one on your router is best)" "$(env_get WA_OFFSITE_PC_HOST)")"
          case "$pch" in ""|*[!A-Za-z0-9.:-]*) say "That is not an address: an IP like 192.168.1.20, or a name." ;; *) break ;; esac
        done
        while :; do
          pcs="$(ask "The shared folder's name" "$(env_get WA_OFFSITE_PC_SHARE)")"
          case "$pcs" in ""|*[!A-Za-z0-9._\ -]*) say "That is not a share name." ;; *) break ;; esac
        done
        pcu="$(ask "The Windows account to sign in with" "$(env_get WA_OFFSITE_PC_USER)")"
        env_set WA_OFFSITE_PC_HOST "$pch"; env_set WA_OFFSITE_PC_SHARE "$pcs"; env_set WA_OFFSITE_PC_USER "$pcu" ;;
      *) env_set WA_OFFSITE_PC_HOST "" ;;
    esac ;;
esac

hr "Where to keep your keys"
sb_now="$(env_or WA_SECRETS_BACKEND files)"
say "World Assistant reads every key through one place. You can change this later in .env."
say "  1) Files in the secrets folder (the default; nothing to install)"
say "  2) OpenBao, a key vault that runs here next to it (set up after the stack starts)"
say "  3) A key vault you already run (HashiCorp Vault or OpenBao)"
say "  4) Your own key manager, through a command (1Password, Bitwarden, pass, sops, AWS, Azure, Google)"
case "$sb_now" in vault) sb_def=3 ;; command) sb_def=4 ;; *) sb_def=1 ;; esac
sb="$(ask "Choose 1, 2, 3 or 4" "$sb_def")"
case "$sb" in
  2) say "After the stack starts, run:  bash scripts/openbao.sh setup   (it creates the vault and switches this on)"
     env_set WA_SECRETS_BACKEND files ;;
  3) env_set WA_SECRETS_BACKEND vault
     env_set WA_VAULT_ADDR "$(ask "Vault address, e.g. https://vault.lan:8200" "$(env_get WA_VAULT_ADDR)")"
     case ":$files:" in *:docker-compose.vault.yml:*) ;; *) files="$files:docker-compose.vault.yml" ;; esac
     say "Put its sign-in (vault_token, or vault_role_id and vault_secret_id) in the secrets folder; see docs/secrets.md." ;;
  4) env_set WA_SECRETS_BACKEND command
     cmd="$(ask "Command that prints the value of {name}, e.g. op read op://Vault/{name}/password" "$(env_get WA_SECRETS_COMMAND | sed "s/^'//; s/'\$//")")"
     case "$cmd" in
       *"'"*) say "That command has a single quote, which .env cannot hold here. Set WA_SECRETS_COMMAND in .env by hand." ;;
       *) env_set WA_SECRETS_COMMAND "'$cmd'" ;;  # quoted: it has spaces, and .env is read by the shell too
     esac ;;
  *) env_set WA_SECRETS_BACKEND files ;;
esac
env_set COMPOSE_FILE "$files"

hr "Secret files"
made="$(bash scripts/init-secrets.sh)"
printf '%s\n' "$made" | grep -E '^(created|filled)' || true
dir="$secrets"
case "$tsq" in
  y|Y|yes)
    k="$(secret_ask "Tailscale auth key (Enter to keep the one you have)")"
    [ -n "$k" ] && { printf '%s' "$k" > "$dir/tailscale_authkey.txt"; chmod 644 "$dir/tailscale_authkey.txt"; }
    ;;
esac
case "$koq" in
  y|Y|yes)
    k="$(secret_ask "Tailscale auth key for KitchenOwl's own device (Enter to keep the one you have)")"
    [ -n "$k" ] && { printf '%s' "$k" > "$dir/kitchenowl_tailscale_authkey.txt"; chmod 644 "$dir/kitchenowl_tailscale_authkey.txt"; }
    ;;
esac
case "$plq" in
  y|Y|yes)
    k="$(secret_ask "Tailscale auth key for the archive's own device (Enter to keep the one you have)")"
    [ -n "$k" ] && { printf '%s' "$k" > "$dir/paperless_tailscale_authkey.txt"; chmod 644 "$dir/paperless_tailscale_authkey.txt"; }
    case "${ploq:-n}" in
      y|Y|yes)
        old_secret="$(sed -n 's/.*"secret": *"\([^"]*\)".*/\1/p' "$dir/paperless_oidc.txt" 2>/dev/null || true)"
        while :; do
          k="$(secret_ask "Pocket ID's client secret for Paperless${old_secret:+ (Enter to keep the one you have)}")"
          k="${k:-$old_secret}"
          case "$k" in
            ""|*[!A-Za-z0-9._~-]*) say "That is not a client secret: copy it again from Pocket ID." ;;
            *) break ;;
          esac
        done
        issuer="https://$(env_or WA_POCKETID_TAILSCALE_NAME id).$(env_get WA_TAILNET)"
        printf '{"openid_connect": {"SCOPE": ["openid", "profile", "email"], "OAUTH_PKCE_ENABLED": true, "APPS": [{"provider_id": "pocketid", "name": "Pocket ID", "client_id": "%s", "secret": "%s", "settings": {"server_url": "%s", "token_auth_method": "client_secret_basic"}}]}}' \
          "$plcid" "$k" "$issuer" > "$dir/paperless_oidc.txt"
        chmod 644 "$dir/paperless_oidc.txt" ;;
      *) [ "${has_plo:-n}" = y ] && { printf '{}' > "$dir/paperless_oidc.txt"; chmod 644 "$dir/paperless_oidc.txt"; } ;;
    esac
    ;;
esac
case "${offq:-n}" in
  y|Y|yes)
    conf="$data/offsite/config/rclone.conf"
    say "OneDrive: on a computer with a browser, install rclone (rclone.org/downloads) and run:  rclone authorize \"onedrive\""
    say "Sign in with the Microsoft account whose OneDrive should hold the backups, then copy the line between the arrows"
    say "(it starts {\"access_token\"...)."
    keep=""; [ -s "$conf" ] && keep=" (Enter to keep the OneDrive you have)"
    tok="$(secret_ask "Paste it here$keep")"
    if [ -n "$tok" ]; then
      at="$(printf '%s' "$tok" | sed -n 's/.*"access_token" *: *"\([^"]*\)".*/\1/p')"
      drive="$(curl -fsS --max-time 20 -H "Authorization: Bearer $at" "${WA_GRAPH_URL:-https://graph.microsoft.com/v1.0}/me/drive" 2>/dev/null || true)"
      did="$(printf '%s' "$drive" | grep -o '"id" *: *"[^"]*"' | head -1 | sed 's/.*"\([^"]*\)"$/\1/' || true)"
      dty="$(printf '%s' "$drive" | sed -n 's/.*"driveType" *: *"\([^"]*\)".*/\1/p')"
      if [ -n "$at" ] && [ -n "$did" ]; then
        printf '[onedrive]\ntype = onedrive\ntoken = %s\ndrive_id = %s\ndrive_type = %s\n' "$tok" "$did" "${dty:-personal}" > "$conf"
        chmod 600 "$conf"; chown 10001:10001 "$conf" 2>/dev/null || true
        say "OneDrive connected (${dty:-personal})."
      else
        say "That sign-in did not reach OneDrive: run  rclone authorize \"onedrive\"  again, then run setup again."
      fi
    fi
    case "${pcq:-n}" in
      y|Y|yes)
        k="$(secret_ask "The Windows account's password, for the PC's shared folder (Enter to keep the one you have)")"
        [ -n "$k" ] && { printf '%s' "$k" > "$dir/offsite_pc_password.txt"; chmod 644 "$dir/offsite_pc_password.txt"; } ;;
    esac
    say "The off-site backups are encrypted with the password in $dir/offsite_restic_password.txt. Copy it into your"
    say "password manager now: if this server is lost, the backups cannot be read without it."
    ;;
esac
case "$pidq" in
  y|Y|yes)
    k="$(secret_ask "Tailscale auth key for Pocket ID's own device (Enter to keep the one you have)")"
    if [ -n "$k" ]; then
      printf '%s' "$k" > "$dir/pocketid_tailscale_authkey.txt"; chmod 644 "$dir/pocketid_tailscale_authkey.txt"
      # A new key means a new device: the saved one is forgotten, or the container keeps using it (and fails with
      # "node not found" once it is removed in the admin console). Remove the old machine there first, so the new one
      # keeps the name.
      if [ -n "$(ls -A "$data/pocketid-tailscale" 2>/dev/null)" ]; then
        rm -rf "${data:?}/pocketid-tailscale/"*
        say "Pocket ID's saved Tailscale device was cleared; it joins again with the new key. Remove the old 'id' machine"
        say "in the Tailscale admin console first, so the new one is called 'id' too (passkeys are tied to the address)."
      fi
    fi
    ;;
esac
if [ "$mq" = 1 ]; then
  pw="$(secret_ask "Broker password (Enter to keep or leave empty)")"
  [ -n "$pw" ] && { printf '%s' "$pw" > "$dir/mqtt_password.txt"; chmod 644 "$dir/mqtt_password.txt"; }
fi

hr "Keys"
say "Each module's keys (all optional, most free) are asked for once it is running, from the same list the Setup page shows:"
say "carry on here at the end, or use the Modules page in the web. Keys you already have in $dir are kept."

addr="$(hostname -I 2>/dev/null | awk '{print $1}')"
addr="${addr:-this-server}"
hr "Done"
say "Settings are in .env; keys are in $dir (one per file)."
if [ "$START" = 0 ]; then
  say "Start it with: docker compose up -d --build"
  exit 0
fi

hr "Starting"
if [ -n "$(env_get WA_IMAGE)" ]; then docker compose up -d; else docker compose up -d --build; fi
for _ in $(seq 1 60); do
  curl -fsS "http://127.0.0.1:$port/healthz" >/dev/null 2>&1 && break
  sleep 3
done
if curl -fsS "http://127.0.0.1:$port/healthz" >/dev/null 2>&1; then
  say ""
  say "World Assistant is running: http://$addr:$port/status"
  say "  From your home network the pages need no token."
  say "  From elsewhere, use the token in $dir/api_token.txt."
  say "  The Status page's Setup list shows what is working; Home Assistant setup is at http://$addr:$port/ha"
  say "  Stops, stations and postcodes load in the next few minutes."
  if [ -t 0 ]; then
    say ""
    where="$(ask "Carry on here (c) with the keys each module needs, or in the web page (w)?" "w")"
    case "$where" in c|C) docker compose exec -it api python -m app.setup_cli ;; esac
  fi
else
  say "It has not answered yet. See what happened with: docker compose logs --tail 50 api migrate"
  exit 1
fi
