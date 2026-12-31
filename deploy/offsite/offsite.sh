#!/usr/bin/env bash
# One off-site backup run (docs/backup.md, "Off-site"): restic snapshots of what is mounted under /src, to one target.
#
#   offsite.sh onedrive     the Microsoft OneDrive (rclone remote "onedrive", its login in /config/rclone.conf)
#   offsite.sh pc           a PC's shared folder over SMB (WA_OFFSITE_PC_HOST, _SHARE, _USER; password from a secret)
#
# Each run: the repository is made if there is none; a snapshot of the newest World Assistant backup (unpacked, as
# world-assistant.tar) and one of every other folder under /src that has something in it;
# on Sundays (or OFFSITE_FORGET=1) old snapshots are forgotten and pruned (7 daily, 5 weekly, 24 monthly, 7 yearly);
# on the 1st of the month (or OFFSITE_CHECK=1) 5% of the data is read back and checked. What happened is written to
# /status/<target>.json for the Settings page. The restic password is a secret: without it the backups cannot be read.
set -uo pipefail
target="${1:-}"
STATUS="${WA_OFFSITE_STATUS_DIR:-/status}"
SRC="${WA_OFFSITE_SRC:-/src}"
SECRETS="${WA_OFFSITE_SECRETS:-/run/secrets}"
mkdir -p "$STATUS" 2>/dev/null || true
started="$(date -u +%FT%TZ)"
t0="$(date +%s)"
export RESTIC_PASSWORD_FILE="${RESTIC_PASSWORD_FILE:-$SECRETS/offsite_restic_password}"
export RESTIC_CACHE_DIR="${RESTIC_CACHE_DIR:-/cache}"
export RCLONE_CONFIG="${RCLONE_CONFIG:-/config/rclone.conf}"
folder="${WA_OFFSITE_FOLDER:-WorldAssistantBackup}"
# restic waits a minute for rclone by default; a first contact with OneDrive can take longer
ro=(-o "rclone.timeout=${WA_OFFSITE_RCLONE_TIMEOUT:-5m}")
# the reason to report: rclone's own error if it gave one, else restic's last line
why() { local r; r="$(printf '%s\n' "$1" | grep -E '^rclone: .*(ERROR|CRITICAL|Failed)' | tail -1 | sed 's/^rclone: [0-9/]* [0-9:]* *//')"
  [ -n "$r" ] && printf '%s' "$r" || printf '%s\n' "$1" | grep -v '"message_type"' | tail -1; }

write() {  # ok error snapshot added_bytes checked
  local tmp="$STATUS/.$target.json"
  printf '{"target":"%s","ok":%s,"error":"%s","started":"%s","finished":"%s","seconds":%s,"snapshot":"%s","added_bytes":%s,"checked":%s}\n' \
    "$target" "$1" "$(printf '%s' "$2" | tr -d '"\\\n\r' | cut -c1-300)" "$started" "$(date -u +%FT%TZ)" "$(( $(date +%s) - t0 ))" "$3" "${4:-0}" "${5:-false}" > "$tmp"
  mv -f "$tmp" "$STATUS/$target.json"
}
fail() { write false "$1" "" 0 false; echo "offsite $target: $1" >&2; exit 1; }

case "$target" in onedrive|pc)
  # running now (the Settings page shows it); gone when the run ends, however it ends
  printf '{"started":"%s"}\n' "$started" > "$STATUS/$target.running" 2>/dev/null || true
  trap 'rm -f "$STATUS/$target.running"' EXIT ;;
esac

case "$target" in
  onedrive)
    [ -s "$RCLONE_CONFIG" ] || fail "OneDrive is not connected: run scripts/setup.sh"
    export RESTIC_REPOSITORY="rclone:onedrive:$folder" ;;
  pc)
    [ -n "${WA_OFFSITE_PC_HOST:-}" ] && [ -n "${WA_OFFSITE_PC_SHARE:-}" ] || fail "no PC is set up"
    pw="$(cat "$SECRETS/offsite_pc_password" 2>/dev/null || true)"
    export RCLONE_CONFIG_PC_TYPE=smb RCLONE_CONFIG_PC_HOST="$WA_OFFSITE_PC_HOST" RCLONE_CONFIG_PC_USER="${WA_OFFSITE_PC_USER:-}"
    RCLONE_CONFIG_PC_PASS="$(rclone obscure "$pw")"; export RCLONE_CONFIG_PC_PASS
    export RESTIC_REPOSITORY="rclone:pc:$WA_OFFSITE_PC_SHARE/$folder" ;;
  *) echo "usage: offsite.sh onedrive|pc" >&2; exit 2 ;;
esac

if ! restic "${ro[@]}" cat config >/dev/null 2>&1; then
  out="$(restic "${ro[@]}" init 2>&1)" || fail "the repository could not be made: $(why "$out")"
fi
# What happened in one restic backup: its summary is added up; 3 (some files could not be read) still made a snapshot
snap=""; added=0; partial=false; unread=""
note() {  # output exit-code
  local summary s a
  summary="$(printf '%s\n' "$1" | grep '"message_type":"summary"' | tail -1)"
  s="$(printf '%s' "$summary" | sed -n 's/.*"snapshot_id":"\([0-9a-f]*\)".*/\1/p')"
  a="$(printf '%s' "$summary" | sed -n 's/.*"data_added":\([0-9]*\).*/\1/p')"
  [ -n "$s" ] && snap="$s"
  added=$(( added + ${a:-0} ))
  if [ "$2" -eq 3 ]; then
    partial=true
    unread="$(printf '%s\n' "$1" | grep '"message_type":"error"' | sed -n 's/.*"item":"\([^"]*\)".*/\1/p' | sort -u)"
  fi
  if [ "$2" -ne 0 ] && [ "$2" -ne 3 ]; then fail "the backup failed: $(why "$1")"; fi
}
unread_words() {  # how many files could not be read, and the first few by name
  local n; n="$(printf '%s\n' "$unread" | grep -c .)"
  if [ "$n" -eq 0 ]; then echo "some files could not be read"; return; fi
  echo "$n file(s) could not be read: $(printf '%s\n' "$unread" | head -3 | sed 's#^/src/##' | paste -sd, - | sed 's/,/, /g')"
}
did=0
# World Assistant's backups: only the newest, unpacked, as world-assistant.tar. restic keeps the history itself, and
# unpacked it can tell what is the same as last night, so a night sends only what changed. (The tar.gz files
# themselves look entirely new to it every night.)
newest="$(ls -1t "$SRC"/world-assistant/wa-*.tar.gz 2>/dev/null | head -1)"
if [ -n "$newest" ]; then
  out="$(restic "${ro[@]}" backup --json --tag nightly --tag "file=$(basename "$newest")" --host world-assistant \
    --stdin-from-command --stdin-filename world-assistant.tar -- gzip -dc "$newest" 2>&1)"
  note "$out" $?
  did=1
fi
# Everything else under /src (the archive's export) as folders
paths=()
for d in "$SRC"/*; do
  [ "$d" = "$SRC/world-assistant" ] && continue
  [ -d "$d" ] && [ -n "$(ls -A "$d" 2>/dev/null)" ] && paths+=("$d")
done
if [ ${#paths[@]} -gt 0 ]; then
  out="$(restic "${ro[@]}" backup --json --no-scan --tag nightly --host world-assistant "${paths[@]}" 2>&1)"
  note "$out" $?
  did=1
fi
[ "$did" = 1 ] || fail "nothing to back up"
# Snapshots from before 0.141.1 held the whole backups folder; nothing newer replaces them, so the keep rules would
# hold one for years. Once a new-style snapshot exists they go (the space comes back at the next prune).
if [ -n "$newest" ]; then
  old="$(restic "${ro[@]}" snapshots --json --path /src/world-assistant 2>/dev/null | grep -o '"id":"[0-9a-f]\{64\}"' | cut -d'"' -f4)"
  if [ -n "$old" ]; then
    # shellcheck disable=SC2086 # one id per word
    restic "${ro[@]}" forget $old >/dev/null 2>&1 || fail "the old snapshots could not be dropped"
  fi
fi
if [ "${OFFSITE_FORGET:-0}" = 1 ] || [ "$(date +%u)" = 7 ]; then
  restic "${ro[@]}" forget --prune --keep-daily 7 --keep-weekly 5 --keep-monthly 24 --keep-yearly 7 >/dev/null 2>&1 || fail "old snapshots could not be pruned"
fi
checked=false
if [ "${OFFSITE_CHECK:-0}" = 1 ] || [ "$(date +%d)" = 01 ]; then
  restic "${ro[@]}" check --read-data-subset=5% >/dev/null 2>&1 || fail "the check found a problem: run restic check by hand (docs/backup.md)"
  checked=true
fi
# Which of World Assistant's backup files this copy still holds (after any pruning), for the Settings page's list
held="$(restic "${ro[@]}" snapshots --json --path /world-assistant.tar 2>/dev/null | grep -o '"file=wa-[^"]*"' | sed 's/^"file=//; s/"$//' | sort -u)"
{ printf '['; first=1; for f in $held; do [ $first = 1 ] || printf ','; printf '"%s"' "$f"; first=0; done; printf ']\n'; } > "$STATUS/.$target.files.json" \
  && mv -f "$STATUS/.$target.files.json" "$STATUS/$target.files.json"
write true "$($partial && unread_words || true)" "$snap" "$added" "$checked"
echo "offsite $target: snapshot $snap, $added bytes added"
