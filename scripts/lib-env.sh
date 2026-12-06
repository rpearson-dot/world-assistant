# shellcheck shell=bash
# Reading and changing .env, for scripts/auto-deploy.sh (the updater applies settings chosen in the app with these).
# The same rules as scripts/setup.sh: the last live line of a key wins, as docker compose reads it.

# env_get KEY -> its value in .env, or nothing
env_get() { if [ -f .env ]; then sed -n "s/^$1=//p" .env | tail -n 1; fi; }

# env_set KEY VALUE: replaces the live line (the last), else the commented-out example, else appends
env_set() {
  local tmp live
  tmp="$(mktemp)"
  touch .env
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

# compose_with FILES PART on|off -> FILES (a COMPOSE_FILE value) with PART added at the end or taken out. Every other
# file keeps its place; docker-compose.yml is always there, first. PART must be a plain docker-compose.*.yml name.
compose_with() {
  local files="${1:-docker-compose.yml}" part="$2" want="$3" out="" f
  case "$part" in
    docker-compose.*.yml) ;;
    *) echo "compose_with: not a compose file name: $part" >&2; return 2 ;;
  esac
  case "$part" in */*|*..*) echo "compose_with: not a plain file name: $part" >&2; return 2 ;; esac
  IFS=':' read -r -a list <<< "$files"
  for f in "${list[@]}"; do
    [ -z "$f" ] || [ "$f" = "$part" ] || [ "$f" = "docker-compose.yml" ] && continue
    out="$out:$f"
  done
  out="docker-compose.yml$out"
  [ "$want" = on ] && out="$out:$part"
  printf '%s' "$out"
}
