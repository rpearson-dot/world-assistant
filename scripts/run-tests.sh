#!/usr/bin/env bash
# Runs ruff and the test suite in containers beside World Assistant (docker-compose.tests.yml).
#
#   scripts/run-tests.sh                        # ruff + the whole suite
#   scripts/run-tests.sh tests/test_pollen.py   # anything given goes to pytest (ruff is skipped)
#   scripts/run-tests.sh shell                  # a shell in the runner, with the services up
#   scripts/run-tests.sh node                   # the services/supermarket tests
#
# It is its own compose project (wa-tests): it never touches the live containers, secrets or database, and the
# throwaway database, Redis and SMB share are removed when it finishes. The source is this checkout, mounted read-only.
set -euo pipefail
cd "$(dirname "$0")/.."

compose=(docker compose -p wa-tests -f docker-compose.tests.yml --profile tests)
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
