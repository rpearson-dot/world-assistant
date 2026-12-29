#!/usr/bin/env bash
# Which of CI's slow checks a change needs (ci.yml's `changes` job). Prints `name=true|false` lines for $GITHUB_OUTPUT.
#
#   rollout      the staged update from the previous release (9 min): migrations, the deploy and update scripts,
#                the compose files, the image and its locked dependencies, and the start-up code
#   pg_upgrade   PostgreSQL 16 to 18 (7 min): its scripts and the compose files
#   openbao      the vault's storage move: its scripts and compose file
#   side_images  the updater and off-site backup images, built and used: their folders, and the scripts they run
#   supermarket  the supermarket service: its folder and the shopping compose files
#
# Everything is true when it cannot tell (no base to compare with, a scheduled or manual run), so the nightly run
# and anything unusual check the lot. Inputs (environment): EVENT, BASE (the commit to compare with).
set -euo pipefail

all() { for k in rollout pg_upgrade openbao side_images supermarket; do echo "$k=true"; done; exit 0; }

case "${EVENT:-}" in pull_request | push) ;; *) all ;; esac
if [ -z "${BASE:-}" ] || [[ "$BASE" =~ ^0+$ ]]; then all; fi
git cat-file -e "$BASE^{commit}" 2>/dev/null || all
files="$(git diff --name-only "$BASE" HEAD)" || all

# A change to CI itself, or to this list, checks everything.
grep -Eq '^\.github/workflows/ci\.yml$|^scripts/ci-changes\.sh$' <<<"$files" && all

has() { grep -Eq "$1" <<<"$files" && echo "$2=true" || echo "$2=false"; }

COMPOSE='^docker-compose[^/]*\.yml$|^COMPOSE_REVISION$'
has "^migrations/|^alembic\.ini$|^deploy/(proxy|updater|tailscale)/|^Dockerfile$|^requirements\.lock$|$COMPOSE|^scripts/(deploy|rollout|updater|auto-deploy|auto-update|lib-[a-z]+|init-secrets|ci-rollout)\.sh$|^app/(main|worker|db|config)\.py$" rollout
has "$COMPOSE|^scripts/(pg-upgrade|ci-pg-upgrade|lib-[a-z]+)\.sh$" pg_upgrade
has "^docker-compose\.(openbao|vault)\.yml$|^deploy/openbao|^scripts/(openbao|ci-openbao-upgrade)\.sh$" openbao
has "^deploy/(updater|offsite)/|^docker-compose\.offsite\.yml$|^scripts/(updater|offsite-run|ci-side-images)\.sh$" side_images
has "^services/supermarket/|^docker-compose\.(supermarket|kitchenowl)\.yml$" supermarket
