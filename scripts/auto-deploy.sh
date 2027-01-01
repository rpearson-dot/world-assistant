#!/usr/bin/env bash
# Nightly automatic update of this server, controlled by the switch on the /status page.
#
#   bash scripts/auto-deploy.sh             # what the nightly schedule runs
#   bash scripts/auto-deploy.sh --dry-run   # say what it would do; change nothing
#   bash scripts/auto-deploy.sh --now       # update now, even with the switch off (the same checks and rollback)
#   bash scripts/auto-deploy.sh --if-requested   # every minute: what was asked on the Settings page, if anything:
#                                                #   Update now, Check for updates, or Restore a backup
#   bash scripts/auto-deploy.sh --check     # look for the newest release and read what changed; install nothing
#   bash scripts/auto-deploy.sh --restore wa-20261021-040000-v0.81.3.tar.gz   # put a backup's data back
#
# When the switch is on it: finds the newest release image, verifies its signature, refuses if the
# release needs newer compose files than this folder has (unless the folder is a git checkout, in which
# case it moves the folder to the release tag), takes a backup, updates, runs the page-and-endpoint
# check, and puts the previous version (and project files) back if that check fails. It reports the
# outcome to the status page. Setup: docs/runbook.md ("Automatic updates on this server").
set -uo pipefail
cd "$(dirname "$0")/.."

# The whole script is one function, read in full before anything runs: this job replaces files in the
# project folder (including this one) part-way through, and bash must not be reading the old file then.
auto_deploy_main() {
  DRY_RUN=0 NOW=0 ASKED=0 CHECK=0 RESTORE="" APPLY=0
  [ "${1:-}" = "--dry-run" ] && DRY_RUN=1
  [ "${1:-}" = "--now" ] && NOW=1
  [ "${1:-}" = "--if-requested" ] && ASKED=1
  [ "${1:-}" = "--check" ] && CHECK=1
  [ "${1:-}" = "--restore" ] && RESTORE="${2:-}"

  if [ -f .env ]; then
    set -a
    # shellcheck disable=SC1091
    . ./.env
    set +a
  fi
  # shellcheck source=scripts/lib-git.sh
  [ -f scripts/lib-git.sh ] && . scripts/lib-git.sh
  # shellcheck source=scripts/lib-env.sh
  [ -f scripts/lib-env.sh ] && . scripts/lib-env.sh
  DATA="${WA_DATA_DIR:-/mnt/user/appdata/world-assistant}"
  SECRETS="${WA_SECRETS_DIR:-/mnt/user/appdata/world-assistant/secrets}"
  API="${AUTO_DEPLOY_API:-http://127.0.0.1:${WA_API_PORT:-8010}}"
  REPO_IMAGE="${AUTO_DEPLOY_IMAGE:-ghcr.io/rpearson-dot/world-assistant}"
  REPO_SLUG="${AUTO_DEPLOY_REPO:-rpearson-dot/world-assistant}"
  COSIGN_IMAGE="${AUTO_DEPLOY_COSIGN_IMAGE:-ghcr.io/sigstore/cosign/cosign:v3.0.6}"
  VERIFY="${AUTO_DEPLOY_VERIFY:-true}"

  log() { printf '%s  %s\n' "$(date '+%F %T')" "$*"; }

  # One run at a time.
  mkdir -p "$DATA" 2>/dev/null || true
  exec 9>"$DATA/auto-deploy.lock"
  flock -n 9 || { [ "$ASKED" = 1 ] || log "Another update is running; stopping."; exit 0; }

  TOKEN="$(cat "$SECRETS/api_token.txt" 2>/dev/null || true)"
  [ -n "$TOKEN" ] || { log "No api_token.txt in $SECRETS; cannot talk to the api."; exit 1; }
  # The updater's own token, when the api has made one (it can make only the updater's calls, and shows in the audit
  # log as "Updater"). The main token stays the fallback, so a missing or stale file never stops an update.
  UTOKEN="$(cat "$DATA/keys/updater_token.txt" 2>/dev/null || true)"
  if [ -n "$UTOKEN" ] && curl -fsS --max-time 10 -H "Authorization: Bearer $UTOKEN" "$API/v1/auto-deploy" >/dev/null 2>&1; then
    TOKEN="$UTOKEN"
  fi
  call() { curl -fsS --max-time 20 -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" "$@"; }

  report() { # result message [from] [to]
    local msg
    msg="$(printf '%s' "$2" | tr -d '"\\' | tr '\n\r' '  ' | cut -c1-900)"
    [ "$DRY_RUN" = 1 ] && return 0
    call -X POST "$API/v1/auto-deploy/report" \
      -d "{\"result\":\"$1\",\"message\":\"$msg\",\"from_version\":\"${3:-}\",\"to_version\":\"${4:-}\"}" >/dev/null 2>&1 || true
  }
  # The checklist on the Settings page: begin KIND, then step ID running|done|failed|skipped [note]. Best effort: a
  # missed tick must never stop an update.
  clean() { printf '%s' "$1" | tr -d '"\\' | tr '\n\r' '  ' | cut -c1-250; }
  begin() { [ "$DRY_RUN" = 1 ] && return 0; call -X POST "$API/v1/auto-deploy/progress" -d "{\"kind\":\"$1\",\"state\":\"start\"}" >/dev/null 2>&1 || true; }
  step() {
    [ "$DRY_RUN" = 1 ] && return 0
    call -X POST "$API/v1/auto-deploy/progress" -d "{\"step\":\"$1\",\"state\":\"$2\",\"note\":\"$(clean "${3:-}")\"}" >/dev/null 2>&1 || true
  }
  finish() { [ "$DRY_RUN" = 1 ] && return 0; call -X POST "$API/v1/auto-deploy/progress" -d "{\"state\":\"finish\",\"note\":\"$(clean "${1:-done}")\"}" >/dev/null 2>&1 || true; }
  set_image() { # ref, or empty to go back to building from this folder
    touch .env
    sed -i '/^WA_IMAGE=/d' .env
    if [ -n "$1" ]; then printf 'WA_IMAGE=%s\n' "$1" >> .env; export WA_IMAGE="$1"; else unset WA_IMAGE; fi
    return 0
  }

  # After a successful update: old release images go (the one before stays, to go back to); and when this runs
  # in the updater container, the updater is brought up to date last, from a separate container, since replacing
  # itself would stop this script part-way.
  prune_old() {
    local keep="$new_ref ${prev_ref:-}" ref id
    docker images --digests --format '{{.Repository}}@{{.Digest}} {{.ID}}' "$REPO_IMAGE" 2>/dev/null | while read -r ref id; do
      case " $keep " in *" $ref "*) continue ;; esac
      docker rmi "$id" >/dev/null 2>&1 && log "Removed the old image $ref."
    done
    return 0
  }
  refresh_updater() {
    [ "${WA_IN_UPDATER:-}" = 1 ] || return 0
    docker run -d --rm --name "${COMPOSE_PROJECT_NAME:-world-assistant}-updater-refresh" \
      -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD:$PWD" -v "$DATA:$DATA" -v "$SECRETS:$SECRETS:ro" -w "$PWD" \
      world-assistant-updater:local sh -c 'sleep 10; docker compose up -d --no-deps --build wa-updater' >/dev/null 2>&1 || true
  }
  # The nightly run also brings Postgres, Redis, the front door and the rest to their newest images: only those
  # with a newer image restart, briefly, at 04:00 (scripts/deploy.sh --infra). Update now leaves them for the night.
  nightly_infra() {
    [ "$NOW" = 0 ] && [ "$DRY_RUN" = 0 ] || return 0
    log "Checking the other containers for newer images..."
    if ! out="$(timeout 1800 bash scripts/deploy.sh --infra 2>&1)"; then
      report failed "updating Postgres, Redis or another container failed: $(printf '%s' "$out" | tail -1)" "$running" "$running"
    fi
    printf '%s\n' "$out" | tail -8
    return 0
  }

  # What the newest release is and what changed since this one, kept by World Assistant: after every look for a release
  # (a check, Update now, the nightly run), so "the newest release" is never older than the last look. The change
  # log comes from the release's tag when this folder is a git checkout, else from the image itself (releases from
  # 0.82 carry it); where neither has it the page says so.
  keep_newest() {
    [ "$DRY_RUN" = 1 ] && return 0
    local tmp body="" newer=false
    tmp="$(mktemp)"
    if [ -d .git ] && command -v wa_git >/dev/null 2>&1; then
      wa_git fetch -q --tags origin >/dev/null 2>&1 || true
      wa_git show "v$new_ver:CHANGELOG.md" > "$tmp" 2>/dev/null || : > "$tmp"
    fi
    [ -s "$tmp" ] || docker run --rm --entrypoint cat "$new_ref" /srv/CHANGELOG.md > "$tmp" 2>/dev/null || : > "$tmp"
    command -v python3 >/dev/null 2>&1 && body="$(python3 scripts/update-notes.py "$tmp" "${running:-0.0.0}" "$new_ver" 2>/dev/null)"
    rm -f "$tmp"
    if [ -z "$body" ]; then
      [ "$new_ver" != "$running" ] && [ "$(printf '%s\n%s\n' "$running" "$new_ver" | sort -V | tail -1)" = "$new_ver" ] && newer=true
      body="{\"version\":\"$new_ver\",\"newer\":$newer,\"notes\":[],\"notes_missing\":\"could not work out what changed\"}"
    fi
    call -X POST "$API/v1/auto-deploy/available" -d "$body" >/dev/null 2>&1 || log "Could not post the result to the api."
    return 0
  }
  # Check for updates: installs nothing.
  check_main() {
    step notes running
    keep_newest
    step notes done
    finish "newest is $new_ver"
    log "Check: running ${running:-unknown}, newest $new_ver."
    return 0
  }

  # Restore a backup: take a safety copy of the data as it is, stop the worker, put the backup back (one transaction:
  # all or nothing), start the api and worker again and check they answer. The restore replaces the settings table the
  # checklist lives in, so the checklist is written again once the api is back.
  restore_main() {
    local name="$1" safety="" out i ok=0
    begin restore
    if [ -z "$name" ]; then
      report failed "restore was asked for without a backup name" "$running"; return 1
    fi
    step safety running
    out="$(docker compose exec -T api python -m app.backup create 2>&1)" || {
      step safety failed "the backup failed"
      report failed "nothing was changed: the safety backup of the current data failed: $(printf '%s' "$out" | tail -1)" "$running"
      log "Safety backup failed; nothing changed."; return 1; }
    safety="$(printf '%s\n' "$out" | sed -n 's/^wrote \([^ ]*\) .*/\1/p')"
    step safety done "$safety"
    step stop running
    if ! docker compose stop worker >/dev/null 2>&1; then
      step stop failed "could not stop the worker"
      report failed "nothing was changed: the worker could not be stopped" "$running"; return 1
    fi
    step stop done
    step restore running "$name"
    if ! out="$(docker compose exec -T api python -m app.backup restore "$name" 2>&1)"; then
      docker compose start worker >/dev/null 2>&1 || true
      step restore failed "nothing was changed"
      report failed "nothing was changed: $(printf '%s' "$out" | grep -v '^ ' | tail -1). The worker is running again. The safety copy is ${safety:-in the backups folder}." "$running"
      log "Restore of $name failed: $out"; return 1
    fi
    log "Restored $name; restarting the api and worker."
    docker compose restart api worker >/dev/null 2>&1 || docker compose up -d api worker >/dev/null 2>&1 || true
    for i in $(seq 1 60); do call "$API/v1/auto-deploy" >/dev/null 2>&1 && { ok=1; break; }; sleep 3; done
    # the data now in the database is the backup's, checklist included: write it again
    begin restore
    step safety done "$safety"; step stop done; step restore done "$name"; step start done
    if [ "$ok" = 1 ]; then
      step check done "the api answers"
      report restored "put back $name (a copy of the data as it was is $safety)" "$running" "$running"
      log "Restore finished."; return 0
    fi
    step check failed "the api did not answer within three minutes"
    report failed "the data was restored from $name, but the api did not answer afterwards. Look at the containers (docs/runbook.md). The previous data is in $safety." "$running" "$running"
    log "Restored, but the api did not come back."; return 1
  }

  # Apply settings chosen in the app that need the server's files: today, whether the database, Redis and front door
  # send their logs too (docker-compose.logging.yml, Logs > Sending). Only the parts the api names, only from the list
  # below, and only compose files and the logs folder are touched.
  apply_main() {
    local want files new part on name
    begin apply
    step files running
    want="$(call "$API/v1/auto-deploy/server")" || { step files failed "the api did not say what to apply"; finish "nothing changed"; return 1; }
    files="$(env_get COMPOSE_FILE)"; files="${files:-${COMPOSE_FILE:-docker-compose.yml}}"
    part=docker-compose.logging.yml  # the one part the app can switch so far
    on=off; printf '%s' "$want" | grep -q "\"$part\":true" && on=on
    new="$(compose_with "$files" "$part" "$on")" || { step files failed "could not work out the compose files"; finish "nothing changed"; return 1; }
    mkdir -p "$DATA/logs" 2>/dev/null || true
    chown 10001:10001 "$DATA/logs" 2>/dev/null || chmod 777 "$DATA/logs" 2>/dev/null || true
    if [ "$new" = "$files" ]; then
      step files done "already as chosen"
    else
      [ "$DRY_RUN" = 1 ] || env_set COMPOSE_FILE "$new"
      step files done "compose files: $new"
      log "COMPOSE_FILE is now $new (was $files)."
    fi
    step restart running
    # Recreate only what the change affects (compose leaves a container alone if its settings did not change)
    if [ "$DRY_RUN" = 0 ] && ! COMPOSE_FILE="$new" docker compose up -d --no-build wa-logs wa-db wa-redis wa-proxy 2>&1; then
      step restart failed "docker compose could not start them (see the updater's log)"
      finish "applied with errors"; return 1
    fi
    step restart done
    step check running
    for name in $(seq 1 60); do call "$API/v1/auto-deploy" >/dev/null 2>&1 && break; sleep 3; done
    if call "$API/v1/auto-deploy" >/dev/null 2>&1; then step check done; finish "applied"; else
      step check failed "the api did not answer within three minutes"; finish "applied, but the api did not answer"; return 1; fi
  }

  state="$(call "$API/v1/auto-deploy")" || { [ "$ASKED" = 1 ] && exit 0; log "The api did not answer at $API."; exit 1; }
  if [ "$ASKED" = 1 ]; then  # every minute: quiet unless "Update now" was pressed
    printf '%s' "$state" | grep -q '"pending":true' || exit 0
    call -X POST "$API/v1/auto-deploy/request/claim" >/dev/null || exit 0
    kind="$(printf '%s' "$state" | sed -n 's/.*"request":{[^}]*"kind":"\([a-z]*\)".*/\1/p')"
    case "$kind" in
      check) log "Check for updates was pressed on the Settings page."; CHECK=1 ;;
      apply) log "Settings that need the server's files were saved (Logs > Sending)."; APPLY=1 ;;
      restore)
        RESTORE="$(printf '%s' "$state" | sed -n 's/.*"request":{[^}]*"backup":"\([^"]*\)".*/\1/p')"
        log "Restore was pressed on the Settings page: ${RESTORE:-no backup named}." ;;
      *) log "Update now was pressed on the Settings page."; NOW=1 ;;
    esac
  fi
  if [ "$APPLY" = 1 ]; then apply_main; exit $?; fi
  if [ "$NOW" = 0 ] && [ "$CHECK" = 0 ] && [ -z "$RESTORE" ] && ! printf '%s' "$state" | grep -q '"enabled":true'; then
    log "Automatic updates are switched off (status page); nothing to do."
    exit 0
  fi
  running="$(printf '%s' "$state" | sed -n 's/.*"running":{"version":"\([^"]*\)".*/\1/p')"
  # The nightly run waits while the car is charging (a restart can make Home Assistant's charging plan stop and
  # restart the charge): exit 75 and the updater tries again in 10 minutes, for up to three hours.
  if [ "$NOW" = 0 ] && [ "$CHECK" = 0 ] && [ -z "$RESTORE" ] && [ "$DRY_RUN" = 0 ] && printf '%s' "$state" | grep -q '"held":true'; then
    why="$(printf '%s' "$state" | sed -n 's/.*"hold":{"held":true,"why":"\([^"]*\)".*/\1/p')"
    log "Holding the nightly update: ${why:-asked to wait}. Trying again in 10 minutes."
    report held "waiting: ${why:-asked to wait}" "$running"
    exit 75
  fi
  prev_ref="${WA_IMAGE:-}"
  if [ -n "$RESTORE" ]; then restore_main "$RESTORE"; exit $?; fi
  log "Running version: ${running:-unknown}. Looking for a newer release..."
  if [ "$CHECK" = 1 ]; then begin check; elif [ "$NOW" = 1 ]; then begin update; fi
  step pull running

  if ! docker pull "$REPO_IMAGE:latest" >/dev/null 2>&1; then
    step pull failed "could not pull the newest release"
    if [ "$CHECK" = 1 ]; then finish "could not pull"; else
      report failed "could not pull the newest release; is the server logged in to ghcr.io? (see the runbook)" "$running"; fi
    log "Could not pull $REPO_IMAGE:latest."; exit 1
  fi
  new_ref="$(docker image inspect "$REPO_IMAGE:latest" --format '{{index .RepoDigests 0}}' 2>/dev/null || true)"
  new_ver="$(docker image inspect "$REPO_IMAGE:latest" --format '{{index .Config.Labels "org.opencontainers.image.version"}}' 2>/dev/null || true)"
  if [ -z "$new_ref" ] || [ -z "$new_ver" ]; then
    step pull failed "could not read the digest or version"
    if [ "$CHECK" = 1 ]; then finish "could not read the release"; else
      report failed "could not read the digest or version of the newest release" "$running"; fi
    log "Could not read the pulled image."; exit 1
  fi
  step pull done "newest is $new_ver"
  if [ "$CHECK" = 1 ]; then check_main; exit $?; fi
  keep_newest

  semver='^[0-9]+\.[0-9]+\.[0-9]+$'
  newest_of() { printf '%s\n%s\n' "$1" "$2" | sort -V | tail -1; }
  if [ "$new_ref" = "$prev_ref" ] || {
    [[ "$running" =~ $semver ]] && [[ "$new_ver" =~ $semver ]] && [ "$(newest_of "$running" "$new_ver")" = "$running" ]; }; then
    [ "$NOW" = 1 ] || { begin update; step pull done "already on ${running}"; }
    report unchanged "already on the newest release (${running})" "$running" "$running"
    log "Already up to date ($running)."
    nightly_infra; exit 0
  fi
  log "Newer release found: $new_ver ($new_ref)"
  [ "$NOW" = 1 ] || { begin update; step pull done "newest is $new_ver"; }  # the nightly run starts its checklist here

  if [ "$VERIFY" = "true" ]; then
    step verify running
    log "Verifying the signature..."
    identity="(?i)https://github.com/${REPO_SLUG}/.github/workflows/release.yml@.*"
    issuer="https://token.actions.githubusercontent.com"
    if command -v cosign >/dev/null 2>&1; then
      cosign verify "$new_ref" --certificate-identity-regexp "$identity" --certificate-oidc-issuer "$issuer" >/dev/null 2>&1
    else
      docker run --rm -v "${DOCKER_CONFIG:-$HOME/.docker}:/root/.docker:ro" "$COSIGN_IMAGE" verify "$new_ref" \
        --certificate-identity-regexp "$identity" --certificate-oidc-issuer "$issuer" >/dev/null 2>&1
    fi
    if [ $? -ne 0 ]; then
      step verify failed "the signature could not be verified"
      report refused "the signature of $new_ver could not be verified, so it was not installed" "$running" "$new_ver"
      log "Signature check failed; not installing."; exit 0
    fi
    step verify done
  else
    step verify skipped "switched off on this server"
  fi

  checkout=0
  [ -d .git ] && checkout=1
  if [ "$checkout" = 0 ]; then
    new_rev="$(docker run --rm --entrypoint cat "$new_ref" /srv/COMPOSE_REVISION 2>/dev/null | tr -dc '0-9')"
    have_rev="$(tr -dc '0-9' < COMPOSE_REVISION 2>/dev/null || true)"
    if [ "${new_rev:-0}" -gt "${have_rev:-0}" ]; then
      report refused "$new_ver needs newer compose files than this folder has (revision ${new_rev}, have ${have_rev:-0}); update the project folder (scripts/git-setup.sh makes that automatic), then run scripts/deploy.sh once" "$running" "$new_ver"
      log "Release $new_ver needs newer files in this folder; not installing."; exit 0
    fi
  fi

  if [ "$DRY_RUN" = 1 ]; then
    log "Dry run: would back up, $([ "$checkout" = 1 ] && echo "move the project files to v$new_ver, ")then update $running -> $new_ver and run the page and endpoint check."
    exit 0
  fi

  prev_schema="$(docker compose exec -T wa-db psql -U worldassistant -d worldassistant -tAc 'select version_num from alembic_version' 2>/dev/null | tr -d '[:space:]')"
  log "Taking a backup first..."
  step backup running
  backup_out="$(docker compose exec -T api python -m app.backup create 2>&1)" || {
    report failed "the backup failed, so nothing was changed: $(printf '%s' "$backup_out" | tail -1)" "$running" "$new_ver"
    log "Backup failed; nothing changed."; exit 1; }
  backup_name="$(printf '%s\n' "$backup_out" | sed -n 's/^wrote \([^ ]*\) .*/\1/p')"
  step backup done "$backup_name"

  prev_head=""
  if [ "$checkout" = 1 ]; then
    prev_head="$(wa_git rev-parse HEAD 2>/dev/null || true)"
    log "Moving the project files to v$new_ver..."
    step files running
    if ! sync_out="$(bash scripts/sync.sh "v$new_ver" 2>&1)"; then
      report failed "could not move the project files to v$new_ver, so nothing was updated: $(printf '%s' "$sync_out" | tail -1)" "$running" "$new_ver"
      log "Could not sync the project files: $sync_out"; exit 1
    fi
    step files done
  else
    step files skipped "this folder is not a git checkout"
  fi
  log "Updating to $new_ver..."
  step deploy running
  set_image "$new_ref"
  WA_WHY_FILE="$(mktemp)"; export WA_WHY_FILE  # scripts/rollout.sh writes here why it went back
  rc=0; bash scripts/deploy.sh --skip-backup || rc=$?
  why="$(head -c 400 "$WA_WHY_FILE" 2>/dev/null || true)"; rm -f "$WA_WHY_FILE"; unset WA_WHY_FILE
  if [ "$rc" = 0 ]; then
    step deploy done "now running $new_ver"
    report updated "now running $new_ver" "$running" "$new_ver"
    log "Updated to $new_ver."
    prune_old; nightly_infra; refresh_updater; exit 0
  fi
  if [ "$rc" = 3 ]; then
    # A staged update that failed a check never took over: the old version answered throughout and still runs.
    # The database keeps what the new version added, which the old one ignores (docs/migrations.md).
    log "$new_ver failed its checks before taking over; ${running:-the previous version} answered throughout."
    if [ -n "$prev_head" ] && ! bash scripts/sync.sh "$prev_head" >/dev/null 2>&1; then
      report failed "$new_ver failed its checks (the running version was not touched), but the project files could not be put back. Run: bash scripts/sync.sh $prev_head" "$running" "$new_ver"
      exit 1
    fi
    set_image "$prev_ref"
    [ -z "$why" ] || step deploy failed "$why"
    report rolled_back "$new_ver failed its checks before taking over, so ${running:-the previous version} kept answering throughout${why:+. Why: $why}" "$running" "$new_ver"
    exit 1
  fi
  if [ "$rc" = 4 ]; then
    report failed "$new_ver is running and answering, but the last step of the update did not finish; see auto-deploy.log" "$running" "$new_ver"
    exit 1
  fi

  log "The update failed its checks; going back to ${running:-the previous version}."
  now_schema="$(docker compose exec -T wa-db psql -U worldassistant -d worldassistant -tAc 'select version_num from alembic_version' 2>/dev/null | tr -d '[:space:]')"
  if [ -n "$prev_schema" ] && [ -n "$now_schema" ] && [ "$prev_schema" != "$now_schema" ]; then
    log "The update changed the database layout ($prev_schema -> $now_schema); undoing that with the new version's own migrations."
    if ! docker compose run --rm --no-deps migrate alembic downgrade "$prev_schema" >/dev/null 2>&1; then
      report failed "$new_ver failed its checks and its database change could not be undone. Restore the backup ${backup_name:-in the backups folder} by hand (docs/backup.md). The new version is still running." "$running" "$new_ver"
      log "Could not undo the database change. Backup: ${backup_name:-unknown}."; exit 1
    fi
  fi
  if [ -n "$prev_head" ] && ! bash scripts/sync.sh "$prev_head" >/dev/null 2>&1; then
    report failed "$new_ver failed its checks and the project files could not be put back. Backup: ${backup_name:-in the backups folder}. Run: bash scripts/sync.sh $prev_head" "$running" "$new_ver"
    log "Could not put the project files back."; exit 1
  fi
  set_image "$prev_ref"
  if bash scripts/deploy.sh --skip-backup; then
    report rolled_back "$new_ver failed its checks; ${running:-the previous version} is running again" "$running" "$new_ver"
    log "Rolled back to ${running:-the previous version}."; exit 1
  fi
  report failed "$new_ver failed its checks and the previous version would not start either. Backup: ${backup_name:-in the backups folder}. See docs/runbook.md" "$running" "$new_ver"
  log "Rollback failed too. Backup: ${backup_name:-unknown}."; exit 1
}

auto_deploy_main "$@"; exit $?
