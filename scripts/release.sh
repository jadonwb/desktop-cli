#!/usr/bin/env bash
# Build a release directory: wheel, target wheelhouses, installer, checksums.
#
#   scripts/release.sh
#
# The result is dist/ and can be copied to another machine without this repo.
# Wheelhouses are built for the target Python ABIs that matter now:
#   cp312 — Ubuntu 24.04
#   cp314 — Arch / Ubuntu 26.04
set -euo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$ROOT/dist"
BUILD="$ROOT/build/release"

cd "$ROOT"
rm -rf "$DIST" "$BUILD"
mkdir -p "$DIST" "$BUILD"

VERSION="$(uv run python -c 'from desktop_mcp import __version__; print(__version__)')"
echo "building desktop-mcp $VERSION"

uv build --wheel --out-dir "$DIST"
rm -f "$DIST/.gitignore"

uv export --format requirements-txt --no-hashes --no-dev --no-emit-project \
  -o "$BUILD/requirements.txt"

# pip download needs pip; the project venv intentionally has none.
python3 -m venv "$BUILD/pipvenv"

for tag in cp312 cp314; do
  pyver="${tag#cp}"
  pyver="${pyver:0:1}.${pyver:1}"
  dest="$DIST/wheelhouse-$tag"
  mkdir -p "$dest"
  echo "downloading $tag wheels"
  if "$BUILD/pipvenv/bin/pip" download \
    --dest "$dest" \
    --only-binary=:all: \
    --platform manylinux2014_x86_64 \
    --python-version "$pyver" \
    --implementation cp \
    --abi "$tag" \
    -r "$BUILD/requirements.txt"; then
    echo "  $dest: $(find "$dest" -name '*.whl' | wc -l) wheels"
  else
    echo "  warning: no complete $tag wheelhouse; online install is required for that Python" >&2
    rm -rf "$dest"
  fi
done

mkdir -p "$DIST/native/input/src"
install -m 0644 native/input/Cargo.toml native/input/Cargo.lock "$DIST/native/input/"
install -m 0644 native/input/src/main.rs "$DIST/native/input/src/"

install -m 0755 scripts/install.sh "$DIST/install.sh"
install -m 0755 scripts/uninstall.sh "$DIST/uninstall.sh"
if [[ -f docs/install.md ]]; then
  install -m 0644 docs/install.md "$DIST/INSTALL.md"
fi

(
  cd "$DIST"
  find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
)

echo
echo "release $VERSION:"
find "$DIST" -maxdepth 2 -type f | sort | sed 's/^/  /'
