#!/bin/sh
# Print the GitHub Release notes for a tag: release-notes/<tag>.md if present, else only
# that version's section of CHANGELOG.md; then the install table. Usage: release_notes.sh v0.14.1
set -eu
TAG="$1"
VER="${TAG#v}"
cd "$(dirname "$0")/.."
if [ -f "release-notes/$TAG.md" ]; then
  cat "release-notes/$TAG.md"
else
  awk -v v="$VER" '
    /^## / { if (found) exit; if (index($0, "## " v " ") == 1 || $0 == "## " v) found = 1 }
    found' CHANGELOG.md
fi
sed "s/VERSION/$VER/g" release-notes/install.md
