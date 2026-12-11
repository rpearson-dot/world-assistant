#!/usr/bin/env bash
# Make this checkout say it is release X.Y.Z: pyproject.toml's version, and CHANGELOG.md's "## [Unreleased]" entries
# moved under "## [X.Y.Z] - today". Run it in the pull request that is to be released, so the release goes straight
# from main once that merges (no separate release pull request, and no second round of CI).
#
#   scripts/bump-version.sh 0.121.0
set -euo pipefail
cd "$(dirname "$0")/.." || exit 1

VERSION="${1:-}"
echo "$VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "usage: $0 X.Y.Z" >&2; exit 2; }
grep -q "^## \[$VERSION\]" CHANGELOG.md && { echo "CHANGELOG.md already has $VERSION" >&2; exit 1; }
grep -q '^## \[Unreleased\]' CHANGELOG.md || { echo "CHANGELOG.md has no '## [Unreleased]' heading" >&2; exit 1; }

sed -i -E "0,/^version = \"[^\"]*\"/s//version = \"$VERSION\"/" pyproject.toml
python3 - "$VERSION" "$(date -u +%F)" <<'PY'
import sys
version, today = sys.argv[1], sys.argv[2]
s = open("CHANGELOG.md", encoding="utf-8").read()
s = s.replace("## [Unreleased]\n", f"## [Unreleased]\n\n## [{version}] - {today}\n", 1)
open("CHANGELOG.md", "w", encoding="utf-8").write(s)
PY
echo "now version $VERSION"
