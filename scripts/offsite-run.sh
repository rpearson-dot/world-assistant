#!/usr/bin/env bash
# Off-site backups, decided by the updater each minute (scripts/updater.sh starts this in the background, one at a time):
#
#   OneDrive  once a night at WA_OFFSITE_AT (default 02:30, before the nightly update)
#   the PC    whenever it answers on the network (SMB, port 445) and its last good copy is more than WA_OFFSITE_PC_HOURS
#             old (default 20): switch the PC on now and then and it catches up by itself; checked every 15 minutes
#
# Before each run World Assistant takes a backup if its newest is getting old (it otherwise only takes one before an update,
# and a night without a release would copy the same one again), and the archive (Paperless-ngx) writes its own complete export, so the backup holds something it can
# restore from. Each run is `docker compose --profile offsite run offsite <target>` (deploy/offsite/offsite.sh).
# Only with docker-compose.offsite.yml in COMPOSE_FILE.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
[ -f .env ] && { set -a; . ./.env; set +a; }
case ":${COMPOSE_FILE:-}:" in *:docker-compose.offsite.yml:*) ;; *) exit 0 ;; esac
DATA="${WA_DATA_DIR:-/mnt/user/appdata/world-assistant}"
STATUS="$DATA/offsite/status"
STAMP="$DATA/offsite/onedrive.day"
AT="${WA_OFFSITE_AT:-02:30}"
# Docker's settings folder is read-only in the updater, and building an image writes there: without a folder of its own every
# build fails, and with it, from 0.142.1 to 0.171.0, every backup.
export BUILDX_CONFIG="${BUILDX_CONFIG:-/tmp/buildx}"
log() { printf '%s  %s\n' "$(date '+%F %T')" "$*"; }

age_h() {  # hours since a target's last good run (a large number if never)
  local f="$STATUS/$1.json"
  [ -f "$f" ] && grep -q '"ok":true' "$f" || { echo 999999; return; }
  echo $(( ( $(date +%s) - $(date -r "$f" +%s) ) / 3600 ))
}

export_archive() {  # Paperless's own export, at most every 6 hours
  case ":${COMPOSE_FILE:-}:" in *:docker-compose.paperless.yml:*) ;; *) return 0 ;; esac
  local mark="$DATA/offsite/paperless-export.done"
  if [ -f "$mark" ] && [ $(( $(date +%s) - $(date -r "$mark" +%s) )) -lt 21600 ]; then return 0; fi
  log "Exporting the archive (Paperless-ngx)..."
  if timeout 7200 docker compose exec -T paperless document_exporter ../export --delete --no-progress-bar >/dev/null 2>&1; then
    touch "$mark"
  else
    log "The archive's export failed: backing up its last export."
  fi
}

fresh_backup() {  # World Assistant's own, when the newest is more than 20 hours old
  local newest
  newest="$(ls -1t "$DATA"/backups/wa-*.tar.gz 2>/dev/null | head -1)"
  if [ -n "$newest" ] && [ $(( $(date +%s) - $(date -r "$newest" +%s) )) -lt 72000 ]; then return 0; fi
  log "Taking a backup first: the newest is $([ -n "$newest" ] && date -r "$newest" '+from %F %H:%M' || echo missing)."
  timeout 7200 docker compose exec -T api python -m app.backup create >/dev/null 2>&1 || log "That backup failed: copying the newest there is."
}

said_nothing() {  # target output: the container never ran, so it could not say why. Say it for it: the page, the assistant and
  local why now  # the daily check only know what is in the status file
  why="$(printf '%s\n' "$2" | grep -v '^ *$' | tail -1 | tr -d '"\\\r' | cut -c1-240)"
  now="$(date -u +%FT%TZ)"
  mkdir -p "$STATUS"
  printf '{"target":"%s","ok":false,"error":"the backup could not start: %s","started":"%s","finished":"%s","seconds":0,"snapshot":"","added_bytes":0,"checked":false}\n' \
    "$1" "${why:-no reason given}" "$now" "$now" > "$STATUS/.$1.host.json" && mv -f "$STATUS/.$1.host.json" "$STATUS/$1.json"
}

run() {
  local out before
  fresh_backup
  export_archive
  log "Backing up to $1..."
  # brought up to date when it can be; the one already here does the job when it cannot
  if ! out="$(timeout 1800 docker compose --profile offsite build offsite 2>&1)"; then
    log "The backup container could not be rebuilt, using the one here: $(printf '%s' "$out" | tail -1)"
  fi
  before="$(cksum "$STATUS/$1.json" 2>/dev/null)"
  if out="$(timeout 21600 docker compose --profile offsite run --rm -T offsite "$1" 2>&1)"; then
    printf '%s\n' "$out" | tail -2
    log "Backed up to $1."
  else
    printf '%s\n' "$out" | tail -5
    [ "$(cksum "$STATUS/$1.json" 2>/dev/null)" != "$before" ] || said_nothing "$1" "$out"
    log "The backup to $1 FAILED (see $STATUS/$1.json)."
  fi
}

now_min=$(( 10#$(date +%H) * 60 + 10#$(date +%M) ))
at_min=$(( 10#${AT%%:*} * 60 + 10#${AT##*:} ))
since=$(( (now_min - at_min + 1440) % 1440 ))
if [ "$since" -lt 60 ] && [ "$(cat "$STAMP" 2>/dev/null)" != "$(date +%F)" ]; then
  mkdir -p "$(dirname "$STAMP")"
  date +%F > "$STAMP"
  run onedrive
fi
if [ -n "${WA_OFFSITE_PC_HOST:-}" ] && [ $(( 10#$(date +%M) % 15 )) -eq 0 ] && [ "$(age_h pc)" -ge "${WA_OFFSITE_PC_HOURS:-20}" ]; then
  if timeout 3 bash -c "exec 3<>/dev/tcp/$WA_OFFSITE_PC_HOST/445" 2>/dev/null; then
    run pc
  fi
fi
