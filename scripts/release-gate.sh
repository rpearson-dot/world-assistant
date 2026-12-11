#!/usr/bin/env bash
# Release gate: refuse to release unless CI has passed on this exact commit. Used by the Release
# workflow; there is deliberately no override. Needs the gh CLI and a token that can read checks.
#
# Inputs (environment): REPO (owner/name), SHA (commit being released), VERSION (X.Y.Z, no "v"),
# EVENT ("dispatch" or "tag"). Optional: WAIT_SECONDS (default 300), POLL_SECONDS (default 15).
#
# Rules, all of which must hold:
#   1. the commit is the current tip of main
#   2. the release v$VERSION does not exist yet (and, for a manual run, neither does the tag)
#   3. the files say they are this version: pyproject.toml's version is $VERSION and CHANGELOG.md has its heading
#      (deploy.sh reads pyproject.toml to choose the release image, so a stale number there leaves a server on the
#      old release without a word)
#   4. the CI checks "test", "secrets", "image", "stack" and "rollout" have all succeeded on the commit; if they are
#      still running or have not started, wait up to WAIT_SECONDS; if any has failed, stop at once.
#      A squash merge makes a new commit with the pull request's files, so when the commit's files are exactly those
#      of its pull request's last commit (the same git tree), the checks that passed there count and CI on main is
#      not waited for. Otherwise (main moved on while the pull request was open) main's own CI must pass.
#      "rollout" runs only when the update path changed (scripts/ci-changes.sh) and nightly, so "skipped" counts
#      for it; every other check must have succeeded.
set -euo pipefail

: "${REPO:?}" "${SHA:?}" "${VERSION:?}" "${EVENT:?}"
WAIT_SECONDS="${WAIT_SECONDS:-300}"
POLL_SECONDS="${POLL_SECONDS:-15}"
REQUIRED=(test secrets image stack rollout)

fail() { printf 'RELEASE REFUSED: %s\n' "$*" >&2; exit 1; }

tip="$(gh api "repos/$REPO/git/ref/heads/main" --jq .object.sha)" || fail "could not read main"
[ "$tip" = "$SHA" ] || fail "commit ${SHA:0:7} is not the tip of main (${tip:0:7}); release from the latest main"

if [ "$EVENT" = "dispatch" ] && gh api "repos/$REPO/git/ref/tags/v$VERSION" >/dev/null 2>&1; then
  fail "the tag v$VERSION already exists"
fi
if gh api "repos/$REPO/releases/tags/v$VERSION" >/dev/null 2>&1; then
  fail "the release v$VERSION already exists"
fi

# The files must say they are this release.
file_at() { gh api "repos/$REPO/contents/$1?ref=$SHA" -H "Accept: application/vnd.github.raw"; }
files_version="$(file_at pyproject.toml | sed -n 's/^version = "\([^"]*\)".*/\1/p' | head -1)" \
  || fail "could not read pyproject.toml at ${SHA:0:7}"
[ "$files_version" = "$VERSION" ] || fail "pyproject.toml says version $files_version, not $VERSION: run scripts/bump-version.sh $VERSION in the pull request"
# read whole, then searched: `file_at ... | grep -q` stops reading at the first match, and with pipefail the cut-off
# download counts as a failure once the file is large
changelog="$(file_at CHANGELOG.md)" || fail "could not read CHANGELOG.md at ${SHA:0:7}"
grep -q "^## \[$VERSION\]" <<<"$changelog" || fail "CHANGELOG.md has no '## [$VERSION]' heading"

# Newest run of each required check on a commit: "name status conclusion"
latest() {
  gh api "repos/$REPO/commits/$1/check-runs?per_page=100" --jq '
    .check_runs | sort_by(.started_at) | group_by(.name) | map(last) | .[]
    | select(.name == "test" or .name == "secrets" or .name == "image" or .name == "stack" or .name == "rollout")
    | "\(.name) \(.status) \(.conclusion // "none")"'
}

# One look at a commit's checks. Returns 0 when all are green, 1 when one failed (FAILED says which), 2 when some
# are still to come (PENDING lists them).
judge() {
  local out line name status conclusion
  PENDING=() FAILED=""
  out="$(latest "$1")" || { FAILED="could not read the CI checks"; return 1; }
  for name in "${REQUIRED[@]}"; do
    line="$(printf '%s\n' "$out" | grep "^$name " || true)"
    if [ -z "$line" ]; then PENDING+=("$name (not started)"); continue; fi
    read -r _ status conclusion <<<"$line"
    if [ "$status" != "completed" ]; then PENDING+=("$name ($status)"); continue; fi
    [ "$conclusion" = "success" ] && continue
    [ "$name" = "rollout" ] && [ "$conclusion" = "skipped" ] && continue
    FAILED="CI check '$name' finished as '$conclusion' on ${1:0:7}"
    return 1
  done
  [ ${#PENDING[@]} -eq 0 ] && return 0
  return 2
}

# The pull request this commit came from, when the commit holds exactly that pull request's last files.
same_files_pr() {
  local pr num head mine theirs
  pr="$(gh api "repos/$REPO/commits/$SHA/pulls" --jq '.[0] | "\(.number) \(.head.sha)"' 2>/dev/null)" || return 1
  read -r num head <<<"$pr"
  [ -n "${head:-}" ] && [ "$head" != "null" ] || return 1
  mine="$(gh api "repos/$REPO/git/commits/$SHA" --jq .tree.sha 2>/dev/null)" || return 1
  theirs="$(gh api "repos/$REPO/git/commits/$head" --jq .tree.sha 2>/dev/null)" || return 1
  [ -n "$mine" ] && [ "$mine" = "$theirs" ] || return 1
  PR_NUM="$num" PR_HEAD="$head"
}

if same_files_pr; then
  deadline=$((SECONDS + WAIT_SECONDS))
  while :; do
    rc=0; judge "$PR_HEAD" || rc=$?
    if [ "$rc" -eq 0 ]; then
      echo "Release gate passed: ${SHA:0:7} is the tip of main, v$VERSION is new, and CI is green on pull request #$PR_NUM (${PR_HEAD:0:7}, the same files)."
      exit 0
    fi
    [ "$rc" -eq 1 ] && break  # failed there: fall back to main's own CI, which may be a re-run that passed
    [ "$SECONDS" -ge "$deadline" ] && break
    echo "Waiting for CI on pull request #$PR_NUM: ${PENDING[*]}"
    sleep "$POLL_SECONDS"
  done
fi

deadline=$((SECONDS + WAIT_SECONDS))
while :; do
  rc=0; judge "$SHA" || rc=$?
  [ "$rc" -eq 1 ] && fail "$FAILED"
  if [ "$rc" -eq 0 ]; then
    echo "Release gate passed: ${SHA:0:7} is the tip of main, v$VERSION is new, and CI is green."
    exit 0
  fi
  if [ "$SECONDS" -ge "$deadline" ]; then
    fail "CI did not finish within ${WAIT_SECONDS}s: ${PENDING[*]}"
  fi
  echo "Waiting for CI: ${PENDING[*]}"
  sleep "$POLL_SECONDS"
done
