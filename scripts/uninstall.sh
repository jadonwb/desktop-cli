#!/usr/bin/env bash
# Remove the items this installer creates.
#
#   ./uninstall.sh              per-user install (~/.local)
#   sudo ./uninstall.sh         system install (/opt, /usr/local/bin)
#   ./uninstall.sh --dry-run    print actions, change nothing
#   --prefix DIR --bin-dir DIR  match a custom install
#
# It removes the command wrapper, the venv, and the udev rule only when the
# install manifest says this installer created them and their content still
# matches. Group membership, host packages, the ydotool service, and credentials
# are left alone.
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

as_root() {
  if (( EUID == 0 )); then
    "$@"
  else
    sudo "$@"
  fi
}

run_root() {
  if (( DRY_RUN )); then
    if (( EUID == 0 )); then
      printf '  +'
    else
      printf '  + sudo'
    fi
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  as_root "$@"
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

MANIFEST="$PREFIX/.desktop-mcp-install"
manifest_present=0
[[ -f "$MANIFEST" ]] && manifest_present=1
manifest() {
  [[ -f "$MANIFEST" ]] || return 0
  sed -n "s/^$1=//p" "$MANIFEST" | head -1
}
if (( ! manifest_present )); then
  warn "no install manifest at $MANIFEST; removing only the command and venv"
fi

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
  die "nothing at $PREFIX matches this installer; remove it manually"
fi

label="removed"
(( DRY_RUN )) && label="would remove"

if (( wrapper_ok )); then
  run rm -f "$BIN_DIR/desktop-mcp"
  echo "  $label $BIN_DIR/desktop-mcp"
else
  warn "left $BIN_DIR/desktop-mcp alone: it is not the wrapper this installer wrote"
fi

if (( prefix_ok )); then
  run rm -rf "$PREFIX/venv"
  echo "  $label $PREFIX/venv"
else
  warn "left $PREFIX/venv alone: it is not the venv this installer created"
fi

# The udev rule is removed only when the manifest says this installer created it
# and the file still has exactly the rule it wrote. A user could have set up
# /dev/uinput separately; that rule is never touched.
udev_rule="$(manifest udev_rule)"
udev_created="$(manifest udev_rule_created)"
udev_content="$(manifest udev_rule_content)"
if [[ "$udev_created" == "1" && -n "$udev_rule" ]]; then
  if [[ ! -e "$udev_rule" ]]; then
    note "udev rule already absent: $udev_rule"
  elif [[ "$(cat "$udev_rule")" == "$udev_content" ]]; then
    run_root rm -f "$udev_rule"
    echo "  $label $udev_rule"
    run_root udevadm control --reload-rules || warn "could not reload udev rules"
    if [[ -e /dev/uinput ]]; then
      run_root udevadm trigger /dev/uinput || warn "could not trigger /dev/uinput"
    fi
  else
    warn "left $udev_rule alone: its content changed since install"
  fi
elif [[ -n "$udev_rule" && -e "$udev_rule" ]]; then
  echo "  left $udev_rule: this install did not create it"
fi

if (( manifest_present && (wrapper_ok || prefix_ok) )); then
  run rm -f "$MANIFEST"
  if (( ! DRY_RUN )) && [[ -d "$PREFIX" && -z "$(ls -A "$PREFIX")" ]]; then
    run rmdir "$PREFIX"
    echo "  removed empty directory $PREFIX"
  fi
fi

cat <<EOF

Left unchanged:
  /dev/uinput group membership
  host packages, ydotool service, credentials

EOF
