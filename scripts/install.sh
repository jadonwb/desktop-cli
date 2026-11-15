#!/usr/bin/env bash
# Install desktop-mcp.
#
#   ./install.sh                 per-user install into ~/.local
#   sudo ./install.sh            system install into /opt and /usr/local/bin
#   ./install.sh --dry-run       print every action, change nothing
#   ./install.sh --check         run the installed doctor and exit
#   ./install.sh --skip-packages do not install host packages
#   ./install.sh --offline       require the bundled wheelhouse
#   ./install.sh --prefix DIR --bin-dir DIR
#   ./install.sh --python PATH
#   ./install.sh --wheel PATH --wheelhouse DIR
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
WITH_DEV=0
FORCE_SYSTEM=0
FORCE_USER=0
PYTHON_OVERRIDE=""
WHEEL_OVERRIDE=""
WHEELHOUSE_OVERRIDE=""
PREFIX_OVERRIDE=""
BIN_OVERRIDE=""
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
    --with-dev) WITH_DEV=1 ;;
    --system) FORCE_SYSTEM=1 ;;
    --user) FORCE_USER=1 ;;
    --prefix) shift; PREFIX_OVERRIDE="${1:?--prefix needs a directory}" ;;
    --bin-dir) shift; BIN_OVERRIDE="${1:?--bin-dir needs a directory}" ;;
    --python) shift; PYTHON_OVERRIDE="${1:?--python needs an interpreter}" ;;
    --wheel) shift; WHEEL_OVERRIDE="${1:?--wheel needs a path}" ;;
    --wheelhouse) shift; WHEELHOUSE_OVERRIDE="${1:?--wheelhouse needs a path}" ;;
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
# installed doctor when the installer itself runs under sudo.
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

# ---- host packages ---------------------------------------------------------
install_host_packages() {
  if (( SKIP_PACKAGES )); then
    note "skipping host packages (--skip-packages)"
    return
  fi
  case "$OS_ID" in
    arch|omarchy)
      local packages=(python python-gobject at-spi2-core grim wtype libnotify rust pkgconf wayland)
      have hyprctl || packages+=(hyprland)
      note "host packages (pacman): ${packages[*]}"
      run_root pacman -S --needed --noconfirm "${packages[@]}"
      ;;
    ubuntu|debian)
      local packages=(python3 python3-venv python3-gi gir1.2-atspi-2.0 at-spi2-core grim wtype libnotify-bin pkg-config libwayland-dev)
      have hyprctl || die "Hyprland is missing. Enable ppa:cppiber/hyprland, install hyprland, then rerun."
      note "host packages (apt): ${packages[*]}"
      run_root apt-get update
      run_root apt-get install -y --no-install-recommends "${packages[@]}"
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

# Native builds use the invoking desktop user's rustup toolchain and cache.
native_tool() {
  local native_home="${TARGET_HOME:-$HOME}"
  as_target env -u RUSTUP_TOOLCHAIN -u RUSTFLAGS -u CARGO_ENCODED_RUSTFLAGS \
    -u CARGO_BUILD_TARGET -u RUSTC -u RUSTC_WRAPPER -u RUSTC_WORKSPACE_WRAPPER \
    HOME="$native_home" CARGO_HOME="$native_home/.cargo" TMPDIR=/tmp \
    RUSTUP_HOME="$native_home/.rustup" PATH="$native_home/.cargo/bin:$PATH" "$@"
}

# Validate native toolchain/cache before modifying the existing venv or wrapper.
NATIVE="$SCRIPT_DIR/native/input"
[[ -f "$NATIVE/Cargo.toml" ]] || die "release is missing native/input sources"
if (( DRY_RUN )); then
  note "would check target-user Rust/Cargo 1.86+ and requested offline cache"
else
  for source in "$NATIVE/Cargo.toml" "$NATIVE/Cargo.lock" "$NATIVE/src/main.rs"; do
    native_tool test -r "$source" || \
      die "native source is unreadable by ${TARGET_USER:-root}: $source; move the release to a readable directory"
  done
  for directory in "$NATIVE" "$NATIVE/src"; do
    native_tool test -x "$directory" || \
      die "native source directory is inaccessible to ${TARGET_USER:-root}: $directory"
  done
  rust_version="$(native_tool rustc --version | cut -d' ' -f2)" || \
    die "Rust/Cargo 1.86+ are required for ${TARGET_USER:-root} (install with rustup)"
  native_tool cargo --version >/dev/null || die "Cargo is required (install with rustup)"
  [[ "$(printf '%s\n' 1.86 "$rust_version" | sort -V | head -1)" == 1.86 ]] || \
    die "Rust 1.86+ required; install a current toolchain with rustup before installing"
  if [[ "$OFFLINE" == yes ]]; then
    native_tool cargo metadata --offline --locked --format-version 1 --manifest-path "$NATIVE/Cargo.toml" >/dev/null || \
      die "offline native dependencies are missing; populate the target user's Cargo cache before installing"
  fi
fi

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

# ---- persistent Wayland input companion ------------------------------------
NATIVE="$SCRIPT_DIR/native/input"
[[ -f "$NATIVE/Cargo.toml" ]] || die "release is missing native/input sources"
if (( DRY_RUN )); then
  printf '  + target-user cargo build --release --locked --manifest-path %q (temporary build, install into %q)\n' "$NATIVE/Cargo.toml" "$VENV/bin/desktop-mcp-input"
else
  # A user-owned temporary output directory keeps the system venv root-owned.
  native_build="$(native_tool mktemp -d -t desktop-mcp-build.XXXXXXXX)"
  trap 'native_tool rm -rf -- "$native_build"' EXIT
  cargo_args=(build --release --locked --manifest-path "$NATIVE/Cargo.toml" --target-dir "$native_build")
  [[ "$OFFLINE" == yes ]] && cargo_args+=(--offline)
  native_tool cargo "${cargo_args[@]}"
  install -m 0755 "$native_build/release/desktop-mcp-input" "$VENV/bin/desktop-mcp-input"
  native_tool rm -rf -- "$native_build"
  trap - EXIT
fi

# Record the items this installer created. The uninstaller removes these known
# items and nothing else. The udev rule uses a unique filename so its ownership
# is unambiguous; group membership is not recorded because it cannot be.
MANIFEST="$PREFIX/.desktop-mcp-install"
# Retain ownership records from the previous installer without changing the rule.
if [[ -f "$MANIFEST" ]]; then
  old_created="$(grep '^udev_rule_created=' "$MANIFEST" | cut -d= -f2- || true)"
  old_rule="$(grep '^udev_rule=' "$MANIFEST" | cut -d= -f2- || true)"
  old_content="$(grep '^udev_rule_content=' "$MANIFEST" | cut -d= -f2- || true)"
  if [[ "$old_created" == 1 && -n "$old_rule" && -n "$old_content" ]]; then
    UDEV_RULE_CREATED=1
    UDEV_RULE_FILE="$old_rule"
    UDEV_RULE_CONTENT="$old_content"
  fi
fi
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

# ---- doctor ----------------------------------------------------------------
note "checking the installation"
doctor_args=(doctor)
if ! target_has_session; then
  doctor_args+=(--no-session)
fi
doctor_status=0
run_target "$BIN_DIR/desktop-mcp" "${doctor_args[@]}" || doctor_status=$?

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
