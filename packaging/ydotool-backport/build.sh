#!/usr/bin/env bash
# Build a noble backport of ydotool 1.0.4.
#
#   ./build.sh --prepare-only     fetch + extract + add noble changelog
#   ./build.sh --native           build on Ubuntu 24.04 with dpkg-buildpackage
#   ./build.sh --native --install build, then apt install the result (sudo)
#   ./build.sh --docker           build in an ubuntu:24.04 container
#
# The release directory already contains the official Ubuntu 26.04 binary,
# which is dependency-compatible with noble. Use --native if you want a
# package rebuilt against noble itself. Docker is optional.
set -euo pipefail
IFS=$'\n\t'

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${OUT:-$HERE/out}"
WORK="${WORK:-${TMPDIR:-/tmp}/desktop-mcp-ydotool-build}"
VERSION="1.0.4-3+noble1"
MODE=""
INSTALL=0
INSIDE=0

for arg in "$@"; do
  case "$arg" in
    --prepare-only) MODE=prepare ;;
    --native) MODE=native ;;
    --docker) MODE=docker ;;
    --install) INSTALL=1 ;;
    --inside) INSIDE=1 ;;
    -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done
[[ -n "$MODE" ]] || { echo "choose --prepare-only, --native, or --docker" >&2; exit 2; }

need() { command -v "$1" >/dev/null 2>&1 || { echo "missing: $1" >&2; exit 1; }; }
need curl
need tar
need xz
need sha256sum

fetch() {
  local base="http://archive.ubuntu.com/ubuntu/pool/universe/y/ydotool"
  local files=(
    ydotool_1.0.4-3_amd64.deb
    ydotool_1.0.4-3.dsc
    ydotool_1.0.4-3.debian.tar.xz
    ydotool_1.0.4.orig.tar.gz
  )
  mkdir -p "$WORK"
  for file in "${files[@]}"; do
    if [[ ! -f "$WORK/$file" ]]; then
      echo "fetching $file" >&2
      curl -fsSL --retry 3 --retry-delay 1 -o "$WORK/$file" "$base/$file"
    fi
  done
  (
    cd "$WORK"
    cp "$HERE/SHA256SUMS" SHA256SUMS
    sha256sum -c SHA256SUMS >&2
  )
}

prepare() {
  fetch
  rm -rf "$WORK/src"
  mkdir -p "$WORK/src"
  tar -xzf "$WORK/ydotool_1.0.4.orig.tar.gz" -C "$WORK/src"
  (
    cd "$WORK/src/ydotool-1.0.4"
    tar -xJf "$WORK/ydotool_1.0.4-3.debian.tar.xz"
    if ! head -1 debian/changelog | grep -qF "$VERSION"; then
      {
        printf 'ydotool (%s) noble; urgency=medium\n\n' "$VERSION"
        printf '  * Backport ydotool 1.0.4 to Ubuntu 24.04 (noble).\n\n'
        printf ' -- desktop-mcp maintainers <noreply@example.invalid>  %s\n\n' "$(date -R)"
        cat debian/changelog
      } > debian/changelog.new
      mv debian/changelog.new debian/changelog
    fi
  )
  echo "$WORK/src/ydotool-1.0.4"
}

if [[ "$MODE" == prepare ]]; then
  source_dir="$(prepare)"
  echo "prepared: $source_dir"
  head -8 "$source_dir/debian/changelog"
  exit 0
fi

if [[ "$MODE" == docker ]]; then
  need docker
  docker info >/dev/null 2>&1 || { echo "docker is not accessible for this user" >&2; exit 1; }
  mkdir -p "$OUT"
  docker run --rm \
    -v "$HERE:/work:ro" \
    -v "$OUT:/out" \
    -e OUT=/out \
    -e WORK=/tmp/ydotool-work \
    ubuntu:24.04 \
    bash -lc 'apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends build-essential cmake debhelper pkgconf scdoc dpkg-dev fakeroot ca-certificates curl && /work/build.sh --native --inside'
  exit $?
fi

# native
source_dir="$(prepare)"
if (( ! INSIDE )); then
  if ! command -v dpkg-buildpackage >/dev/null 2>&1; then
    cat >&2 <<'EOF'
dpkg-buildpackage is missing. On Ubuntu 24.04:
  sudo apt-get install -y build-essential cmake debhelper pkgconf scdoc dpkg-dev fakeroot
Then rerun ./build.sh --native.
EOF
    exit 1
  fi
fi

(
  cd "$source_dir"
  dpkg-buildpackage -us -uc -b
)
deb="$(find "$WORK/src" -maxdepth 1 -name "ydotool_${VERSION}_amd64.deb" -print -quit)"
[[ -n "$deb" ]] || { echo "build finished but no .deb found" >&2; exit 1; }
mkdir -p "$OUT"
cp "$deb" "$OUT/"
echo "built: $OUT/$(basename "$deb")"
if command -v dpkg-deb >/dev/null 2>&1; then
  dpkg-deb -f "$OUT/$(basename "$deb")" Package Version Depends
fi
if (( INSTALL )); then
  sudo apt-get install -y "$OUT/$(basename "$deb")"
fi
