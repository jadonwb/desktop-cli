#!/usr/bin/env bash
# Install desktop-mcp from a release directory.
#
#   ./install.sh                 per-user install into ~/.local
#   ./install.sh --dry-run       print every action, change nothing
#   ./install.sh --check         run the installed doctor only
#   ./install.sh --offline       require the bundled wheelhouse
#   ./install.sh --no-system     do not install host packages
#   ./install.sh --setup-uinput  install the udev rule and user unit (sudo)
#   ./install.sh --ydotool-deb PATH  install a local ydotool 1.0.4 backport
#   ./install.sh --system        system install under /opt (run as root)
#
# The release directory must contain the wheel and (for offline) a
# wheelhouse-<cpXXX> directory. See docs/install.md.
set -euo pipefail
IFS=$'\n\t'

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${HOME}/.local/share/desktop-mcp"
BIN_DIR="${HOME}/.local/bin"
SYSTEM=0
CHECK_ONLY=0
DRY_RUN=0
ASSUME_YES=0
OFFLINE=auto
NO_SYSTEM=0
SETUP_UINPUT=0
WITH_DEV=0
PYTHON_OVERRIDE=""
WHEEL_OVERRIDE=""
WHEELHOUSE_OVERRIDE=""
YDB_DEB_OVERRIDE=""
RELOGIN=0
YDOTOOL_OK=1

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

have() {
  command -v "$1" >/dev/null 2>&1
}

while (($#)); do
  case "$1" in
    --check) CHECK_ONLY=1 ;;
    --dry-run) DRY_RUN=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    --offline) OFFLINE=yes ;;
    --online) OFFLINE=no ;;
    --no-system) NO_SYSTEM=1 ;;
    --setup-uinput) SETUP_UINPUT=1 ;;
    --with-dev) WITH_DEV=1 ;;
    --system) SYSTEM=1; PREFIX=/opt/desktop-mcp; BIN_DIR=/usr/local/bin ;;
    --prefix) shift; PREFIX="${1:?--prefix needs a directory}" ;;
    --bin-dir) shift; BIN_DIR="${1:?--bin-dir needs a directory}" ;;
    --python) shift; PYTHON_OVERRIDE="${1:?--python needs an interpreter}" ;;
    --wheel) shift; WHEEL_OVERRIDE="${1:?--wheel needs a path}" ;;
    --wheelhouse) shift; WHEELHOUSE_OVERRIDE="${1:?--wheelhouse needs a path}" ;;
    --ydotool-deb) shift; YDB_DEB_OVERRIDE="${1:?--ydotool-deb needs a path}" ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done

if (( SYSTEM )) && (( EUID != 0 )); then
  die "--system requires root; run with sudo or use the per-user installer"
fi
if (( SYSTEM )) && (( EUID == 0 )) && [[ -n ${SUDO_USER:-} ]]; then
  # Keep the wrapper readable by users.
  chmod 755 "$PREFIX" "$BIN_DIR" 2>/dev/null || true
fi

# ---- installed check -------------------------------------------------------
if (( CHECK_ONLY )); then
  [[ -x "$PREFIX/venv/bin/desktop-mcp-doctor" ]] || \
    die "no installed venv at $PREFIX; run install.sh first"
  exec "$PREFIX/venv/bin/desktop-mcp-doctor" --no-session
fi

# ---- distro ----------------------------------------------------------------
if [[ -r /etc/os-release ]]; then
  # shellcheck disable=SC1091
  . /etc/os-release
else
  die "cannot read /etc/os-release"
fi
OS_ID="${ID:-unknown}"
OS_VER="${VERSION_ID:-}"
DISTRO="${PRETTY_NAME:-$OS_ID $OS_VER}"
note "desktop-mcp installer: $DISTRO"
if (( DRY_RUN )); then note "dry run: no files or packages will be changed"; fi

# ---- ydotool 1.0.4 backport ------------------------------------------------
YDB_DEB=""
if [[ -n "$YDB_DEB_OVERRIDE" ]]; then
  YDB_DEB="$YDB_DEB_OVERRIDE"
else
  for candidate in "$SCRIPT_DIR/ydotool-backport"/ydotool_1.0.4-*.deb \
                   "$SCRIPT_DIR"/ydotool_1.0.4-*.deb; do
    if [[ -f "$candidate" ]]; then
      YDB_DEB="$candidate"
      break
    fi
  done
fi
if [[ -n "$YDB_DEB" ]]; then
  [[ -f "$YDB_DEB" ]] || die "ydotool backport not found: $YDB_DEB"
  YDB_DEB="$(cd "$(dirname "$YDB_DEB")" && pwd)/$(basename "$YDB_DEB")"
  if [[ "$OS_ID" == ubuntu || "$OS_ID" == debian ]]; then
    note "ydotool 1.0.4 backport: $YDB_DEB"
  fi
fi

# ---- host packages ---------------------------------------------------------
install_host_packages() {
  if (( NO_SYSTEM )); then
    note "skipping host packages (--no-system)"
    [[ -z "$YDB_DEB" ]] || note "skipping the ydotool backport too (--no-system)"
    return
  fi
  case "$OS_ID" in
    arch|omarchy)
      local packages=(python python-gobject at-spi2-core grim wtype ydotool imagemagick libnotify)
      have hyprctl || packages+=(hyprland)
      note "host packages (pacman): ${packages[*]}"
      if (( DRY_RUN )); then
        run sudo pacman -S --needed "${packages[@]}"
      else
        sudo pacman -S --needed "${packages[@]}"
      fi
      ;;
    ubuntu|debian)
      local packages=(python3 python3-venv python3-gi gir1.2-atspi-2.0 at-spi2-core grim wtype imagemagick libnotify-bin)
      have hyprctl || die "Hyprland is missing. Enable ppa:cppiber/hyprland, install hyprland, then rerun."
      note "host packages (apt): ${packages[*]}"
      if (( DRY_RUN )); then
        run sudo apt-get update
        run sudo apt-get install -y "${packages[@]}"
        if [[ -n "$YDB_DEB" ]]; then
          run sudo apt-get install -y "$YDB_DEB"
        fi
      else
        sudo apt-get update
        sudo apt-get install -y "${packages[@]}"
        if [[ -n "$YDB_DEB" ]]; then
          sudo apt-get install -y "$YDB_DEB"
        elif ! have ydotool; then
          warn "no ydotool 1.0.4 backport in this release; pointer/scroll/drag will be unavailable"
          YDOTOOL_OK=0
        fi
      fi
      ;;
    *)
      warn "unsupported distro $OS_ID; install the host packages listed in docs/install.md"
      NO_SYSTEM=1
      ;;
  esac
}

# Returns the installed ydotool version (for example 1.0.4 or 0.1.8).
ydotool_version() {
  if have pacman; then
    pacman -Q ydotool 2>/dev/null | awk '{print $2}'
  elif have dpkg-query; then
    dpkg-query -W -f='${Version}' ydotool 2>/dev/null || true
  elif have ydotool; then
    printf 'unknown\n'
  fi
}

check_ydotool() {
  local version
  version="$(ydotool_version)"
  if [[ -z "$version" || "$version" == "unknown" ]]; then
    warn "ydotool is not installed; pointer/scroll/drag will be unavailable"
    YDOTOOL_OK=0
    return
  fi
  # Compare major.minor; 1.0.4 is the first supported release.
  local major minor
  major="$(printf '%s' "$version" | sed -E 's/^([0-9]+)\..*/\1/; t; s/.*/0/')"
  minor="$(printf '%s' "$version" | sed -E 's/^[0-9]+\.([0-9]+).*/\1/; t; s/.*/0/')"
  if (( major < 1 )); then
    warn "ydotool $version is too old; install the 1.0.4 backport (Ubuntu 24.04) or a newer package"
    YDOTOOL_OK=0
  fi
  note "ydotool version: $version"
}

install_host_packages
check_ydotool

# ---- python ----------------------------------------------------------------
# The venv must see the system PyGObject/Atspi typelib. A newer Python cannot
# import a C extension built for the system Python, so validate the interpreter
# instead of assuming a version.
python_ok() {
  "$1" -c 'import gi; gi.require_version("Atspi", "2.0"); from gi.repository import Atspi' >/dev/null 2>&1
}

PY=""
if [[ -n "$PYTHON_OVERRIDE" ]]; then
  have "$PYTHON_OVERRIDE" || die "python not found: $PYTHON_OVERRIDE"
  python_ok "$PYTHON_OVERRIDE" || \
    die "$PYTHON_OVERRIDE cannot import gi/Atspi; use the system Python or install matching PyGObject"
  PY="$PYTHON_OVERRIDE"
else
  for candidate in python3 python3.12 python3.13 python3.14 python; do
    have "$candidate" || continue
    if python_ok "$candidate"; then PY="$candidate"; break; fi
  done
fi
[[ -n "$PY" ]] || die "no Python can import gi/Atspi. Install python3-gi/gir1.2-atspi-2.0 (Ubuntu) or python-gobject (Arch)."
note "python: $PY ($("$PY" -c 'import sys; print(".".join(map(str, sys.version_info[:3])))'))"

# Prefer mise-managed uv when it is not on PATH; uv is optional.
UV=""
if have uv; then
  UV="$(command -v uv)"
elif have mise && mise which uv >/dev/null 2>&1; then
  UV="$(mise which uv)"
elif [[ -x "$HOME/.local/share/mise/shims/uv" ]]; then
  UV="$HOME/.local/share/mise/shims/uv"
fi

# ---- venv -----------------------------------------------------------------
VENV="$PREFIX/venv"
if [[ ! -x "$VENV/bin/python" ]]; then
  run mkdir -p "$PREFIX" "$BIN_DIR"
  if [[ -n "$UV" ]]; then
    run "$UV" venv --python "$PY" --system-site-packages "$VENV"
  else
    run "$PY" -m venv --system-site-packages "$VENV"
  fi
fi

if (( ! DRY_RUN )); then
  "$VENV/bin/python" -c 'import gi; gi.require_version("Atspi", "2.0"); from gi.repository import Atspi' >/dev/null 2>&1 || \
    die "the venv cannot import gi/Atspi. It was created from a Python different from the system PyGObject build; rerun with --python $PY"
fi

if [[ -x "$VENV/bin/python" ]]; then
  PY_TAG="$("$VENV/bin/python" -c 'import sys; print("cp%d%d" % sys.version_info[:2])')"
else
  PY_TAG="$("$PY" -c 'import sys; print("cp%d%d" % sys.version_info[:2])')"
fi
note "venv: $VENV ($PY_TAG)"

# ---- wheel and wheelhouse --------------------------------------------------
if [[ -n "$WHEEL_OVERRIDE" ]]; then
  WHEEL="$WHEEL_OVERRIDE"
else
  WHEEL="$(find "$SCRIPT_DIR" -maxdepth 1 -type f -name 'desktop_mcp-*.whl' | sort -V | tail -1)"
fi
[[ -n "$WHEEL" && -f "$WHEEL" ]] || die "no desktop_mcp wheel next to $SCRIPT_DIR; pass --wheel"

if [[ -n "$WHEELHOUSE_OVERRIDE" ]]; then
  WHEELHOUSE="$WHEELHOUSE_OVERRIDE"
elif [[ -d "$SCRIPT_DIR/wheelhouse-$PY_TAG" ]]; then
  WHEELHOUSE="$SCRIPT_DIR/wheelhouse-$PY_TAG"
elif [[ -d "$SCRIPT_DIR/wheelhouse" ]]; then
  WHEELHOUSE="$SCRIPT_DIR/wheelhouse"
else
  WHEELHOUSE=""
fi

if [[ "$OFFLINE" == yes && -z "$WHEELHOUSE" ]]; then
  die "offline install requested but no wheelhouse-$PY_TAG exists"
fi

INSTALL_CMD=()
if [[ -n "$UV" ]]; then
  INSTALL_CMD=("$UV" pip install --python "$VENV/bin/python")
else
  INSTALL_CMD=("$VENV/bin/python" -m pip install)
fi
if [[ -n "$WHEELHOUSE" ]]; then
  INSTALL_CMD+=(--no-index --find-links "$WHEELHOUSE")
fi
INSTALL_CMD+=("$WHEEL")
if (( WITH_DEV )); then
  INSTALL_CMD+=(pytest)
fi
note "installing $(basename "$WHEEL")${WHEELHOUSE:+ from $(basename "$WHEELHOUSE")}"
run "${INSTALL_CMD[@]}"

# ---- wrappers --------------------------------------------------------------
write_wrapper() {
  local target="$1" command="$2"
  if (( DRY_RUN )); then
    printf '  + write %s -> %s\n' "$target" "$command"
    return
  fi
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$VENV/bin/$command" > "$target"
  chmod 755 "$target"
}

run mkdir -p "$BIN_DIR"
write_wrapper "$BIN_DIR/desktop-mcp" desktop-mcp
write_wrapper "$BIN_DIR/desktop-mcp-doctor" desktop-mcp-doctor
write_wrapper "$BIN_DIR/desktop-plan" desktop-plan
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) warn "$BIN_DIR is not on PATH; add it or call $BIN_DIR/desktop-mcp directly" ;;
esac

# ---- uinput / ydotool ------------------------------------------------------
uinput_writable() {
  "$PY" -c 'import os,sys; sys.exit(0 if os.access("/dev/uinput", os.W_OK) else 1)' >/dev/null 2>&1
}

uinput_rule='KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"'

setup_uinput() {
  note "configuring /dev/uinput"
  if (( DRY_RUN )); then
    printf '  + printf %%s\\n %q | sudo tee /etc/udev/rules.d/80-uinput.rules\n' "$uinput_rule"
    run sudo udevadm control --reload-rules
    run sudo udevadm trigger /dev/uinput
    printf '  + optionally: sudo usermod -aG input %s\n' "${SUDO_USER:-$USER}"
    return
  fi
  if [[ ! -f /etc/udev/rules.d/80-uinput.rules ]] || \
     ! grep -qF "$uinput_rule" /etc/udev/rules.d/80-uinput.rules 2>/dev/null; then
    printf '%s\n' "$uinput_rule" | sudo tee /etc/udev/rules.d/80-uinput.rules >/dev/null
  fi
  sudo udevadm control --reload-rules
  sudo udevadm trigger /dev/uinput
  local group
  group="$(stat -c '%G' /dev/uinput 2>/dev/null || printf 'input')"
  if ! id -nG "${SUDO_USER:-$USER}" | tr ' ' '\n' | grep -qx "$group"; then
    sudo usermod -aG "$group" "${SUDO_USER:-$USER}"
    RELOGIN=1
  fi
}

if uinput_writable; then
  note "/dev/uinput is writable"
elif (( SETUP_UINPUT )); then
  setup_uinput
else
  note "/dev/uinput is not writable"
  cat <<EOF
  Run the installer with --setup-uinput to apply:
    $uinput_rule
    sudo udevadm control --reload-rules
    sudo udevadm trigger /dev/uinput
    (only if needed) sudo usermod -aG <group> $USER
  Then log out and back in if the group changed.
EOF
fi

# The user unit is per-user; no sudo.
unit=""
for candidate in ydotool.service ydotoold.service; do
  if systemctl --user list-unit-files "$candidate" >/dev/null 2>&1; then
    unit="$candidate"
    break
  fi
done
if [[ -n "$unit" ]]; then
  note "enabling $unit (user)"
  run systemctl --user enable --now "$unit" || warn "could not enable $unit over this session; run it from the graphical session"
else
  warn "no ydotool user unit found; install the distro unit or create one (see docs/install.md)"
fi

# ---- doctor ----------------------------------------------------------------
note "running the install-time doctor (session checks skipped)"
doctor_status=0
if (( DRY_RUN )); then
  printf '  + %s --no-session\n' "$VENV/bin/desktop-mcp-doctor"
else
  "$VENV/bin/desktop-mcp-doctor" --no-session || doctor_status=$?
fi

if (( RELOGIN )); then
  warn "log out and back in for the uinput group change; the full doctor will fail until then"
fi
if (( YDOTOOL_OK == 0 )); then
  warn "ydotool is missing or older than 1.0.4; pointer/scroll/drag will not work until it is fixed"
fi

cat <<EOF

Installed:
  binary   $BIN_DIR/desktop-mcp
  venv     $VENV
  doctor   $BIN_DIR/desktop-mcp-doctor

OpenCode MCP snippet (keep the key provider personal):
  "desktop": {
    "type": "local",
    "command": ["$BIN_DIR/desktop-mcp"],
    "environment": {
      "TYPESAFE_API_KEY_COMMAND": "<your provider command>"
    }
  }

Run the full doctor from the graphical session:
  $BIN_DIR/desktop-mcp-doctor
EOF

exit "$doctor_status"
