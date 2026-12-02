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

hr "Home Assistant"
host_now="$(env_get WA_MQTT_HOST)"
case "$host_now" in
  wa-mqtt) choice_now=2 ;;
  "") choice_now=3 ;;
  *) choice_now=1 ;;
esac
say "World Assistant sends its sensors to Home Assistant through an MQTT broker."
say "  1) Home Assistant already has a broker (its Mosquitto add-on, or your own container)"
say "  2) Run a broker here for it"
say "  3) I don't use Home Assistant (you can change this later)"
mq="$(ask "Choose 1, 2 or 3" "$choice_now")"
files="$(env_or COMPOSE_FILE docker-compose.yml)"
# keep any other overlays (vault, graph, traefik); the broker and routing ones are decided below
files="$(printf '%s' "$files" | tr ':' '\n' | grep -v -e '^docker-compose.mqtt.yml$' -e '^docker-compose.routing.yml$' \
  -e '^docker-compose.graph.yml$' -e '^docker-compose.tailscale.yml$' -e '^docker-compose.kitchenowl.yml$' \
  -e '^docker-compose.supermarket.yml$' -e '^docker-compose.tests.yml$' | paste -sd: - || true)"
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
if [ "$mq" = 1 ]; then
  pw="$(secret_ask "Broker password (Enter to keep or leave empty)")"
  [ -n "$pw" ] && { printf '%s' "$pw" > "$dir/mqtt_password.txt"; chmod 644 "$dir/mqtt_password.txt"; }
fi

hr "Keys (all optional, all free)"
say "Paste a key and press Enter, or just press Enter to skip (or keep the one you have)."
say "Nothing you paste is shown. Each line says what it unlocks and where to get the key."
key() {  # key FILE "what it unlocks" "where"
  local f="$dir/$1.txt" state="not set" v
  [ -s "$f" ] && state="set"
  say ""
  say "$2 ($state)"
  say "  get one at: $3"
  v="$(secret_ask "  $1")"
  if [ -n "$v" ]; then
    printf '%s' "$v" > "$f"
    chmod 644 "$f"
    say "  saved."
  fi
}
key nh_subscription_key "National Highways: closures and speed limits on motorways and major A roads" "https://developer.data.nationalhighways.co.uk/"
key nh_subscription_key_secondary "National Highways secondary key (same page; optional)" "https://developer.data.nationalhighways.co.uk/"
key fuel_finder_client_id "Fuel Finder: every UK station's prices (client id)" "https://www.gov.uk/guidance/access-the-latest-fuel-prices-and-forecourt-data-via-api-or-email"
key fuel_finder_client_secret "Fuel Finder (client secret)" "the same page"
key tfl_app_key "TfL: London buses, the bus tracker, train boards (works without, slower)" "https://api-portal.tfl.gov.uk/"
key nr_access_token "National Rail: live departures from any station" "https://raildata.org.uk/"
key bods_api_key "Bus Open Data Service: live bus positions anywhere in Britain" "https://data.bus-data.dft.gov.uk/"
key tfwm_app_id "Transport for West Midlands: the region's own bus and tram times (application ID)" "https://api-portal.tfwm.org.uk/"
key tfwm_app_key "Transport for West Midlands (application key)" "the same page"
key gridserve_api_key "GRIDSERVE: their EV chargers, how many work and are free, and prices" "https://www.gridserve.com/open-data/"
key ukpn_api_key "UK Power Networks: power cuts, street works and local carbon intensity (London, South East, East)" "https://ukpowernetworks.opendatasoft.com/"
key skiddle_api_key "Skiddle: what is on near you" "https://www.skiddle.com/api/"
key datathistle_token "Data Thistle: theatre, comedy, exhibitions, family days out (token lasts 30 days)" "https://api.datathistle.com/"
key ticketmaster_api_key "Ticketmaster: concerts, sport and shows near you" "https://developer.ticketmaster.com/"
key pollen_api_key "Polleninformation: pollen forecasts (personal use, 40 requests a day)" "https://www.polleninformation.at/en/data-interface"
key octopus_api_key "Octopus Energy: your tariff and Saving Sessions" "https://octopus.energy/dashboard/new/accounts/personal-details/api-access"
key dvla_api_key "DVLA: your vehicles' tax and MOT status (apply for a key)" "https://developer-portal.driver-vehicle-licensing.api.gov.uk/"
key dvsa_mot_api_key "DVSA MOT history: tests and advisories (also needs the client id, secret and token URL from its email)" "https://documentation.history.mot.api.gov.uk/mot-history-api/register"
key what3words_api_key "what3words: three words for a place on Here, and three words to a place (free plan)" "https://accounts.what3words.com/select-plan"
if [ -s "$dir/octopus_api_key.txt" ]; then
  env_set WA_OCTOPUS_ACCOUNT "$(ask "  Octopus account number (A-1234ABCD)" "$(env_get WA_OCTOPUS_ACCOUNT)")"
fi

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
