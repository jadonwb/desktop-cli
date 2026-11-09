#!/usr/bin/env bash
# Install desktop-mcp.
#
#   ./install.sh                 per-user install into ~/.local
#   sudo ./install.sh            system install into /opt and /usr/local/bin
#   ./install.sh --dry-run       print every action, change nothing
#   ./install.sh --check         run the installed doctor and exit
#   ./install.sh --skip-packages do not install host packages
#   ./install.sh --no-uinput     do not configure /dev/uinput
#   ./install.sh --offline       require the bundled wheelhouse
#   ./install.sh --prefix DIR --bin-dir DIR
#   ./install.sh --python PATH
#   ./install.sh --wheel PATH --wheelhouse DIR
#   ./install.sh --ydotool-deb PATH
#
# The release directory must contain the wheel and (offline) a
# wheelhouse-<cpXXX> directory. See docs/install.md.
set -euo pipefail
IFS=$'\n\t'
umask 022

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

DRY_RUN=0
CHECK_ONLY=0
OFFLINE=auto
SKIP_PACKAGES=0
SETUP_UINPUT=1
WITH_DEV=0
FORCE_SYSTEM=0
FORCE_USER=0
PYTHON_OVERRIDE=""
WHEEL_OVERRIDE=""
WHEELHOUSE_OVERRIDE=""
YDB_DEB_OVERRIDE=""
PREFIX_OVERRIDE=""
BIN_OVERRIDE=""
RELOGIN=0
YDOTOOL_OK=1
UDEV_RULE_CREATED=0
UDEV_RULE_FILE=/etc/udev/rules.d/99-desktop-mcp-uinput.rules
UDEV_RULE_CONTENT=""

usage() {
  sed -n '2,17p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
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

have() {
  command -v "$1" >/dev/null 2>&1
}

# Run a command as root. Under sudo this prints the sudo form in a dry run.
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
  if (( EUID == 0 )); then
    "$@"
  else
    sudo "$@"
  fi
}

as_root() {
  if (( EUID == 0 )); then
    "$@"
  else
    sudo "$@"
  fi
}

while (($#)); do
  case "$1" in
    --check) CHECK_ONLY=1 ;;
    --dry-run) DRY_RUN=1 ;;
    --yes|-y) : ;;  # accepted for compatibility; the installer has no prompts
    --offline) OFFLINE=yes ;;
    --online) OFFLINE=no ;;
    --skip-packages|--no-system) SKIP_PACKAGES=1 ;;
    --no-uinput) SETUP_UINPUT=0 ;;
    --setup-uinput) SETUP_UINPUT=1 ;;  # now the default; accepted for compatibility
    --with-dev) WITH_DEV=1 ;;
    --system) FORCE_SYSTEM=1 ;;
    --user) FORCE_USER=1 ;;
    --prefix) shift; PREFIX_OVERRIDE="${1:?--prefix needs a directory}" ;;
    --bin-dir) shift; BIN_OVERRIDE="${1:?--bin-dir needs a directory}" ;;
    --python) shift; PYTHON_OVERRIDE="${1:?--python needs an interpreter}" ;;
    --wheel) shift; WHEEL_OVERRIDE="${1:?--wheel needs a path}" ;;
    --wheelhouse) shift; WHEELHOUSE_OVERRIDE="${1:?--wheelhouse needs a path}" ;;
    --ydotool-deb) shift; YDB_DEB_OVERRIDE="${1:?--ydotool-deb needs a path}" ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done

# ---- mode ------------------------------------------------------------------
if (( EUID == 0 )); then
  (( FORCE_USER )) && die "a per-user install runs as your user, not root: rerun without sudo"
  SYSTEM=1
else
  (( FORCE_SYSTEM )) && die "a system install needs root: sudo ./install.sh"
  SYSTEM=0
fi

if (( SYSTEM )); then
  PREFIX="${PREFIX_OVERRIDE:-/opt/desktop-mcp}"
  BIN_DIR="${BIN_OVERRIDE:-/usr/local/bin}"
  TARGET_USER="${SUDO_USER:-}"
  [[ "$TARGET_USER" == "root" ]] && TARGET_USER=""
else
  PREFIX="${PREFIX_OVERRIDE:-${HOME}/.local/share/desktop-mcp}"
  BIN_DIR="${BIN_OVERRIDE:-${HOME}/.local/bin}"
  TARGET_USER="$(id -un)"
fi

TARGET_UID=""
TARGET_HOME=""
if [[ -n "$TARGET_USER" ]]; then
  TARGET_UID="$(id -u "$TARGET_USER" 2>/dev/null || true)"
  TARGET_HOME="$(getent passwd "$TARGET_USER" 2>/dev/null | cut -d: -f6 || true)"
fi
TARGET_RUNTIME="${TARGET_UID:+/run/user/$TARGET_UID}"

# Run a command as the user who owns the install. Used for the doctor and the
# per-user ydotool unit when the installer itself runs under sudo.
as_target() {
  if [[ -z "$TARGET_USER" || "$TARGET_USER" == "$(id -un)" ]]; then
    "$@"
    return
  fi
  if have runuser; then
    runuser -u "$TARGET_USER" -- env \
      XDG_RUNTIME_DIR="$TARGET_RUNTIME" \
      DBUS_SESSION_BUS_ADDRESS="unix:path=$TARGET_RUNTIME/bus" \
      "$@"
  else
    sudo -u "$TARGET_USER" env \
      XDG_RUNTIME_DIR="$TARGET_RUNTIME" \
      DBUS_SESSION_BUS_ADDRESS="unix:path=$TARGET_RUNTIME/bus" \
      "$@"
  fi
}

run_target() {
  if (( DRY_RUN )); then
    printf '  +'
    [[ -n "$TARGET_USER" && "$TARGET_USER" != "$(id -un)" ]] && printf ' [%s]' "$TARGET_USER"
    printf ' %q' "$@"
    printf '\n'
    return 0
  fi
  as_target "$@"
}

target_has_session() {
  [[ -n "$TARGET_RUNTIME" && -d "$TARGET_RUNTIME/hypr" ]]
}

# ---- installed check -------------------------------------------------------
if (( CHECK_ONLY )); then
  BIN="$(command -v desktop-mcp 2>/dev/null || true)"
  [[ -n "$BIN" ]] || BIN="$BIN_DIR/desktop-mcp"
  [[ -x "$BIN" ]] || die "desktop-mcp is not installed; run ./install.sh first"
  doctor_args=(doctor)
  target_has_session || doctor_args+=(--no-session)
  as_target "$BIN" "${doctor_args[@]}"
  exit $?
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
MODE="per-user"
(( SYSTEM )) && MODE="system"
note "desktop-mcp installer: $DISTRO ($MODE)"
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
  if (( SKIP_PACKAGES )); then
    note "skipping host packages (--skip-packages)"
    return
  fi
  case "$OS_ID" in
    arch|omarchy)
      local packages=(python python-gobject at-spi2-core grim wtype ydotool imagemagick libnotify)
      have hyprctl || packages+=(hyprland)
      note "host packages (pacman): ${packages[*]}"
      run_root pacman -S --needed --noconfirm "${packages[@]}"
      ;;
    ubuntu|debian)
      local packages=(python3 python3-venv python3-gi gir1.2-atspi-2.0 at-spi2-core grim wtype imagemagick libnotify-bin)
      have hyprctl || die "Hyprland is missing. Enable ppa:cppiber/hyprland, install hyprland, then rerun."
      note "host packages (apt): ${packages[*]}"
      run_root apt-get update
      run_root apt-get install -y --no-install-recommends "${packages[@]}"
      if [[ -n "$YDB_DEB" ]]; then
        run_root apt-get install -y "$YDB_DEB"
      elif ! have ydotool; then
        warn "no ydotool 1.0.4 backport in this release; pointer/scroll/drag will be unavailable"
        YDOTOOL_OK=0
      fi
      ;;
    *)
      warn "unsupported distro $OS_ID; install the host packages listed in docs/install.md"
      ;;
  esac
}

# ---- python ----------------------------------------------------------------
# The venv must see the system PyGObject/Atspi typelib. A newer Python cannot
# import a C extension built for the system Python, so validate the interpreter
# instead of assuming a version.
python_ok() {
  "$1" -c 'import gi; gi.require_version("Atspi", "2.0"); from gi.repository import Atspi' >/dev/null 2>&1
}

# Prefer uv when it is available to this user; the venv module is the fallback.
UV=""
if have uv; then
  UV="$(command -v uv)"
elif (( ! SYSTEM )); then
  if have mise && mise which uv >/dev/null 2>&1; then
    UV="$(mise which uv)"
  elif [[ -x "$HOME/.local/share/mise/shims/uv" ]]; then
    UV="$HOME/.local/share/mise/shims/uv"
  fi
fi

install_host_packages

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
  local major
  major="$(printf '%s' "$version" | sed -E 's/^([0-9]+)\..*/\1/; t; s/.*/0/')"
  if (( major < 1 )); then
    warn "ydotool $version is too old; install the 1.0.4 backport (Ubuntu 24.04) or a newer package"
    YDOTOOL_OK=0
  fi
  note "ydotool version: $version"
}

check_ydotool

# ---- venv -----------------------------------------------------------------
VENV="$PREFIX/venv"
if [[ ! -x "$VENV/bin/python" ]]; then
  note "creating $VENV"
  if (( DRY_RUN )); then
    printf '  + mkdir -p %q %q\n' "$PREFIX" "$BIN_DIR"
    if [[ -n "$UV" ]]; then
      printf '  + %q venv --python %q --system-site-packages %q\n' "$UV" "$PY" "$VENV"
    else
      printf '  + %q -m venv --system-site-packages %q\n' "$PY" "$VENV"
    fi
  else
    mkdir -p "$PREFIX" "$BIN_DIR"
    if [[ -n "$UV" ]]; then
      "$UV" venv --python "$PY" --system-site-packages "$VENV"
    else
      "$PY" -m venv --system-site-packages "$VENV"
    fi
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
VERSION="$(basename "$WHEEL" | sed -E 's/^desktop_mcp-([^-]+)-.*/\1/')"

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
if (( DRY_RUN )); then
  printf '  +'
  printf ' %q' "${INSTALL_CMD[@]}"
  printf '\n'
else
  "${INSTALL_CMD[@]}"
fi

# The system venv is read and executed by every user.
if (( SYSTEM )) && (( ! DRY_RUN )); then
  chmod -R a+rX "$PREFIX"
fi

# ---- command ---------------------------------------------------------------
write_wrapper() {
  local target="$1" command="$2"
  if (( DRY_RUN )); then
    printf '  + write %s -> %s\n' "$target" "$command"
    return
  fi
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$VENV/bin/$command" > "$target"
  chmod 755 "$target"
}

if (( ! DRY_RUN )); then
  mkdir -p "$BIN_DIR"
fi
write_wrapper "$BIN_DIR/desktop-mcp" desktop-mcp

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) warn "$BIN_DIR is not on PATH; add it or call $BIN_DIR/desktop-mcp directly" ;;
esac

# Never delete a prior install from an installer. If a per-user wrapper
# shadows /usr/local/bin, report it and point at the separate uninstaller.
if (( SYSTEM )) && [[ -n "$TARGET_HOME" ]]; then
  shadowing=""
  user_bin="$TARGET_HOME/.local/bin"
  for name in desktop-mcp desktop-mcp-doctor desktop-plan; do
    file="$user_bin/$name"
    [[ -f "$file" ]] || continue
    if grep -qs 'desktop-mcp/venv/bin' "$file"; then
      shadowing="$file"
      break
    fi
  done
  if [[ -n "$shadowing" ]]; then
    warn "an earlier per-user install shadows the system command:"
    warn "  $shadowing"
    warn "remove it manually if you no longer need it"
  fi
fi

# ---- uinput ----------------------------------------------------------------
uinput_group() {
  local group=""
  if [[ -e /dev/uinput ]]; then
    group="$(stat -c '%G' /dev/uinput 2>/dev/null || true)"
  fi
  if [[ -z "$group" || "$group" == "root" ]]; then
    if [[ "$OS_ID" == ubuntu || "$OS_ID" == debian ]]; then
      group="input"
    else
      group="uinput"
    fi
  fi
  printf '%s\n' "$group"
}

target_can_write_uinput() {
  [[ -e /dev/uinput ]] || return 1
  if [[ -z "$TARGET_USER" || "$TARGET_USER" == "$(id -un)" ]]; then
    [[ -w /dev/uinput ]]
    return
  fi
  if have runuser; then
    runuser -u "$TARGET_USER" -- test -w /dev/uinput 2>/dev/null
  else
    sudo -u "$TARGET_USER" test -w /dev/uinput 2>/dev/null
  fi
}

setup_uinput() {
  local group rule
  group="$(uinput_group)"
  rule="KERNEL==\"uinput\", GROUP=\"$group\", MODE=\"0660\", OPTIONS+=\"static_node=uinput\""
  UDEV_RULE_FILE=/etc/udev/rules.d/99-desktop-mcp-uinput.rules
  UDEV_RULE_CONTENT="$rule"
  UDEV_RULE_CREATED=1
  note "configuring /dev/uinput (group $group)"

  if (( DRY_RUN )); then
    printf '  + printf %%s\\n %q | sudo tee %s\n' "$rule" "$UDEV_RULE_FILE"
    run_root udevadm control --reload-rules
    if [[ -e /dev/uinput ]]; then
      run_root udevadm trigger /dev/uinput
    fi
    if [[ -n "$TARGET_USER" ]] && ! id -nG "$TARGET_USER" | tr ' ' '\n' | grep -qx "$group"; then
      printf '  + sudo usermod -aG %q %q\n' "$group" "$TARGET_USER"
    fi
    return
  fi

  if [[ ! -f "$UDEV_RULE_FILE" ]] || ! grep -qxF "$rule" "$UDEV_RULE_FILE" 2>/dev/null; then
    if [[ -f "$UDEV_RULE_FILE" ]]; then
      warn "updating $UDEV_RULE_FILE to the current /dev/uinput group"
    fi
    printf '%s\n' "$rule" | as_root tee "$UDEV_RULE_FILE" >/dev/null
  fi
  as_root udevadm control --reload-rules
  if [[ -e /dev/uinput ]]; then
    as_root udevadm trigger /dev/uinput
  fi

  if [[ -n "$TARGET_USER" ]] && ! id -nG "$TARGET_USER" | tr ' ' '\n' | grep -qx "$group"; then
    note "adding $TARGET_USER to group $group"
    as_root usermod -aG "$group" "$TARGET_USER"
    RELOGIN=1
  fi
}

if (( SETUP_UINPUT )); then
  if target_can_write_uinput; then
    note "/dev/uinput is writable"
  elif (( DRY_RUN )); then
    setup_uinput
  else
    setup_uinput
    if target_can_write_uinput; then
      note "/dev/uinput is writable"
    fi
  fi
else
  note "skipping /dev/uinput setup (--no-uinput)"
fi

# Record the items this installer created. The uninstaller removes these known
# items and nothing else. The udev rule uses a unique filename so its ownership
# is unambiguous; group membership is not recorded because it cannot be.
MANIFEST="$PREFIX/.desktop-mcp-install"
if (( DRY_RUN )); then
  printf '  + write %s\n' "$MANIFEST"
else
  {
    printf 'format=1\n'
    printf 'version=%s\n' "$VERSION"
    printf 'prefix=%s\n' "$PREFIX"
    printf 'bin=%s\n' "$BIN_DIR/desktop-mcp"
    printf 'udev_rule=%s\n' "$UDEV_RULE_FILE"
    printf 'udev_rule_created=%s\n' "$UDEV_RULE_CREATED"
    if (( UDEV_RULE_CREATED )); then
      printf 'udev_rule_content=%s\n' "$UDEV_RULE_CONTENT"
    fi
  } > "$MANIFEST"
  chmod 644 "$MANIFEST"
fi

# The ydotool service is a user unit; it needs the graphical user session.
unit=""
if as_target systemctl --user list-unit-files ydotool.service >/dev/null 2>&1; then
  unit=ydotool.service
elif as_target systemctl --user list-unit-files ydotoold.service >/dev/null 2>&1; then
  unit=ydotoold.service
fi
if [[ -n "$unit" ]]; then
  note "enabling $unit"
  run_target systemctl --user enable --now "$unit" || \
    warn "could not enable $unit from this session; run it from the graphical session"
else
  warn "no ydotool user unit found; install the distro unit or create one (see docs/install.md)"
fi

# ---- doctor ----------------------------------------------------------------
note "checking the installation"
doctor_args=(doctor)
if ! target_has_session; then
  doctor_args+=(--no-session)
fi
doctor_status=0
run_target "$BIN_DIR/desktop-mcp" "${doctor_args[@]}" || doctor_status=$?

if (( RELOGIN )); then
  warn "log out and back in for the /dev/uinput group change"
fi
if (( YDOTOOL_OK == 0 )); then
  warn "ydotool is missing or older than 1.0.4; pointer/scroll/drag will not work until it is fixed"
fi

cat <<EOF

Installed:
  command   $BIN_DIR/desktop-mcp
  venv      $VENV

MCP client:
  "desktop": {
    "type": "local",
    "command": ["desktop-mcp"],
    "environment": {
      "TYPESAFE_API_KEY_COMMAND": "<your provider command>"
    }
  }

Check it again:
  desktop-mcp doctor
EOF

exit "$doctor_status"
