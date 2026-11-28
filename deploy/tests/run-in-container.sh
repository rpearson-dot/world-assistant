#!/bin/bash
# Runs inside wa-tests: waits for the test services, then runs ruff and pytest on the mounted source.
# Arguments go to pytest (e.g. wa-run-tests tests/test_pollen.py -k route).
set -euo pipefail
cd /src

for i in $(seq 1 60); do pg_isready -q -d "${WA_TEST_PG_ADMIN_URL:-postgresql://wa:wa@wa-test-db:5432/wa_test}" && break; sleep 1; done
pg_isready -d "${WA_TEST_PG_ADMIN_URL:-postgresql://wa:wa@wa-test-db:5432/wa_test}" >/dev/null || { echo "the test database did not start" >&2; exit 1; }
for i in $(seq 1 30); do (echo > /dev/tcp/wa-test-smb/4445) 2>/dev/null && break; sleep 1; done
(echo > /dev/tcp/wa-test-smb/4445) 2>/dev/null || echo "note: the SMB share is not up, so tests/test_ha_smb.py will skip" >&2

# The source is mounted read-only; keep caches off it.
export PYTHONPYCACHEPREFIX=/tmp/pycache
if [ "$#" -eq 0 ]; then
  ruff check --no-cache .
fi
exec python -m pytest -q -rfE -p no:cacheprovider "$@"
