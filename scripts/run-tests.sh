#!/usr/bin/env bash
# Runs ruff and the test suite in containers beside World Assistant (docker-compose.tests.yml).
#
#   scripts/run-tests.sh                        # ruff + the whole suite
#   scripts/run-tests.sh tests/test_pollen.py   # anything given goes to pytest (ruff is skipped)
#   scripts/run-tests.sh shell                  # a shell in the runner, with the services up
#   scripts/run-tests.sh node                   # the services/supermarket tests
#   scripts/run-tests.sh --record               # as the first argument: also write .test-results/latest.txt
#
# --record keeps a result to read afterwards (the version, the time, PASSED or FAILED, then the output): .test-results/
# in this folder (not in git), the last ten runs, latest.txt always the newest. scripts/deploy.sh does it after an
# update when WA_TESTS_AFTER_DEPLOY=1 is in .env. Nothing in it is secret: the tests hold no keys.
#
# It is its own compose project (wa-tests): it never touches the live containers, secrets or database, and the
# throwaway database, Redis and SMB share are removed when it finishes. The source is this checkout, mounted read-only.
set -euo pipefail
cd "$(dirname "$0")/.."

record=0
[ "${1:-}" = "--record" ] && { record=1; shift; }

compose=(docker compose -p wa-tests -f docker-compose.tests.yml --profile tests)

if [ "$record" = 1 ]; then
  # One run at a time: a deploy while a run is still going leaves the running one alone.
  [ -z "$("${compose[@]}" ps -q 2>/dev/null)" ] || { echo "A test run is already going; not starting another."; exit 0; }
  out=.test-results; mkdir -p "$out"; tmp="$(mktemp "$out/run.XXXXXX")"; stamp="$(date +%Y%m%d-%H%M%S)"
  version="$(sed -n 's/^version = "\([^"]*\)".*/\1/p' pyproject.toml | head -1)"
  commit="$(git -c safe.directory='*' rev-parse --short HEAD 2>/dev/null || echo unknown)"
  rc=0; bash "$0" "$@" >"$tmp" 2>&1 || rc=$?
  {
    echo "World Assistant tests: $([ "$rc" = 0 ] && echo PASSED || echo "FAILED (exit $rc)")"
    echo "version $version, commit $commit, $(date '+%Y-%m-%d %H:%M:%S %Z')"
    echo "arguments: ${*:-none (ruff and the whole suite)}"
    echo "----"
    tail -n 400 "$tmp"
  } >"$out/test-$stamp.txt"
  rm -f "$tmp"; cp "$out/test-$stamp.txt" "$out/latest.txt"
  # keep the last ten dated files
  # shellcheck disable=SC2012
  ls -1t "$out"/test-*.txt | tail -n +11 | while read -r f; do rm -f "$f"; done
  echo "Result: $out/latest.txt"
  exit "$rc"
fi

cleanup() { "${compose[@]}" down -v --remove-orphans >/dev/null 2>&1 || true; }
trap cleanup EXIT

"${compose[@]}" build wa-tests >/dev/null

case "${1:-}" in
  shell)
    "${compose[@]}" run --rm --entrypoint bash wa-tests ;;
  node)
    # Needs write access for node_modules, so it works on a copy in the container's /tmp.
    "${compose[@]}" run --rm --entrypoint bash wa-tests -c \
      'cp -r /src/services/supermarket /tmp/sm && cd /tmp/sm && npm ci --ignore-scripts --no-audit --no-fund && npm test' ;;
  *)
    "${compose[@]}" run --rm wa-tests "$@" ;;
esac
