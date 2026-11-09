#!/usr/bin/env bash
# Download the pinned Ubuntu 26.04 ydotool 1.0.4 source/binary package.
#
#   scripts/fetch-ydotool-backport.sh [DEST]
#
# The binary is dependency-compatible with noble: libc6 >= 2.34 and
# init-system-helpers >= 1.52; noble has 2.39 and 1.66. The source package is
# included so the binary can be rebuilt on noble.
set -euo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEST="${1:-$ROOT/build/ydotool-backport}"
SUMS="$ROOT/packaging/ydotool-backport/SHA256SUMS"
BASE="http://archive.ubuntu.com/ubuntu/pool/universe/y/ydotool"
FILES=(
  ydotool_1.0.4-3_amd64.deb
  ydotool_1.0.4-3.dsc
  ydotool_1.0.4-3.debian.tar.xz
  ydotool_1.0.4.orig.tar.gz
)

command -v curl >/dev/null 2>&1 || { echo "curl is required" >&2; exit 1; }
mkdir -p "$DEST"

for file in "${FILES[@]}"; do
  if [[ ! -f "$DEST/$file" ]]; then
    echo "fetching $file"
    curl -fsSL --retry 3 --retry-delay 1 -o "$DEST/$file" "$BASE/$file"
  fi
done

(
  cd "$DEST"
  cp "$SUMS" SHA256SUMS
  sha256sum -c SHA256SUMS
)
echo "ydotool 1.0.4 files verified in $DEST"
