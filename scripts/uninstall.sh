#!/usr/bin/env bash
# Remove the install created by this release.
#
#   ./uninstall.sh              per-user install (~/.local)
#   sudo ./uninstall.sh         system install (/opt, /usr/local/bin)
#   ./uninstall.sh --dry-run    print actions, change nothing
#   --prefix DIR --bin-dir DIR  match a custom install
#
# This uninstaller matches one release. It reads the manifest the installer
# wrote and refuses to touch an install with a different version. Older
# installs are removed by hand. Host packages, /dev/uinput, group membership,
# and the ydotool service are left alone.
set -euo pipefail
IFS=$'\n\t'
umask 022

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DRY_RUN=0
FORCE_SYSTEM=0
PREFIX_OVERRIDE=""
BIN_OVERRIDE=""

usage() {
  sed -n '2,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

note() {
  printf '\n%s\n' "$*"
}

warn() {
  printf 'warning: %s\n' "$*" >&2
}

run() {
  if (( DRY_RUN )); then
    printf '  +'
    printf ' %q' "$@"
    printf '\n'
  else
    "$@"
  fi
}

while (($#)); do
  case "$1" in
    --dry-run) DRY_RUN=1 ;;
    --system) FORCE_SYSTEM=1 ;;
    --prefix) shift; PREFIX_OVERRIDE="${1:?--prefix needs a directory}" ;;
    --bin-dir) shift; BIN_OVERRIDE="${1:?--bin-dir needs a directory}" ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done

if (( EUID == 0 )); then
  SYSTEM=1
else
  (( FORCE_SYSTEM )) && die "a system uninstall needs root: sudo ./uninstall.sh"
  SYSTEM=0
fi

if (( SYSTEM )); then
  PREFIX="${PREFIX_OVERRIDE:-/opt/desktop-mcp}"
  BIN_DIR="${BIN_OVERRIDE:-/usr/local/bin}"
else
  PREFIX="${PREFIX_OVERRIDE:-${HOME}/.local/share/desktop-mcp}"
  BIN_DIR="${BIN_OVERRIDE:-${HOME}/.local/bin}"
fi

MODE="per-user"
(( SYSTEM )) && MODE="system"
note "desktop-mcp uninstaller: $MODE"
note "  prefix  $PREFIX"
note "  bin     $BIN_DIR"
(( DRY_RUN )) && note "dry run: no files will be removed"

# The release directory carries the version this uninstaller belongs to.
WHEEL="$(find "$SCRIPT_DIR" -maxdepth 1 -type f -name 'desktop_mcp-*.whl' \
  | sort -V | tail -1)"
[[ -n "$WHEEL" ]] || die "no desktop_mcp wheel next to $SCRIPT_DIR; run the uninstaller from the matching release directory"
VERSION="$(basename "$WHEEL" | sed -E 's/^desktop_mcp-([^-]+)-.*/\1/')"

MANIFEST="$PREFIX/.desktop-mcp-install"
[[ -f "$MANIFEST" ]] || die "no matching install manifest at $MANIFEST; this install was not created by the $VERSION release. Remove it manually."

manifest() {
  sed -n "s/^$1=//p" "$MANIFEST" | head -1
}

[[ "$(manifest format)" == "1" ]] || die "unknown manifest format at $MANIFEST"
manifest_version="$(manifest version)"
manifest_prefix="$(manifest prefix)"
manifest_bin="$(manifest bin)"

[[ "$manifest_version" == "$VERSION" ]] || \
  die "$PREFIX is version $manifest_version; this uninstaller matches $VERSION. Use the matching release, or remove it manually."
[[ "$manifest_prefix" == "$PREFIX" ]] || \
  die "manifest prefix is $manifest_prefix, not $PREFIX"
[[ "$manifest_bin" == "$BIN_DIR/desktop-mcp" ]] || \
  die "manifest command is $manifest_bin, not $BIN_DIR/desktop-mcp"

# The uninstaller acts only on files with the exact shape the installer wrote.
wrapper_is_ours() {
  local file="$1" expected="$2"
  [[ -f "$file" && ! -L "$file" ]] || return 1
  [[ "$(sed -n '1p' "$file" 2>/dev/null)" == "#!/bin/sh" ]] || return 1
  [[ "$(sed -n '2p' "$file" 2>/dev/null)" == "exec \"$expected\" \"\$@\"" ]] || return 1
  [[ "$(wc -l < "$file" 2>/dev/null)" -eq 2 ]] || return 1
}

prefix_is_ours() {
  local prefix="$1"
  [[ -d "$prefix/venv" ]] || return 1
  [[ -f "$prefix/venv/pyvenv.cfg" ]] || return 1
  [[ -x "$prefix/venv/bin/desktop-mcp" ]] || return 1
  grep -qs 'desktop_mcp' "$prefix/venv/bin/desktop-mcp" || return 1
}

wrapper_ok=0
prefix_ok=0
wrapper_is_ours "$BIN_DIR/desktop-mcp" "$PREFIX/venv/bin/desktop-mcp" && wrapper_ok=1
prefix_is_ours "$PREFIX" && prefix_ok=1

if (( ! wrapper_ok && ! prefix_ok )); then
  die "nothing at $PREFIX matches the $VERSION install; remove it manually"
fi

label="removed"
(( DRY_RUN )) && label="would remove"

if (( wrapper_ok )); then
  run rm -f "$BIN_DIR/desktop-mcp"
  echo "  $label $BIN_DIR/desktop-mcp"
else
  warn "left $BIN_DIR/desktop-mcp alone: it is not the wrapper this release wrote"
fi

if (( prefix_ok )); then
  run rm -rf "$PREFIX/venv"
  echo "  $label $PREFIX/venv"
else
  warn "left $PREFIX/venv alone: it is not the venv this release created"
fi

if (( wrapper_ok || prefix_ok )); then
  run rm -f "$MANIFEST"
  if (( ! DRY_RUN )) && [[ -d "$PREFIX" && -z "$(ls -A "$PREFIX")" ]]; then
    run rmdir "$PREFIX"
    echo "  removed empty directory $PREFIX"
  fi
fi

cat <<EOF

Left unchanged:
  host packages, /dev/uinput rule and group, ydotool service, credentials

EOF
