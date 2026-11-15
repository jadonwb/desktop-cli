#!/usr/bin/env bash
# Set up desktop-mcp on a supported Linux desktop.
#
#   scripts/setup.sh            install host packages, create the venv, run doctor
#   scripts/setup.sh --check    only run the doctor (no changes)
#   scripts/setup.sh --no-system  skip host package installation
#   scripts/setup.sh --with-optional  include recording tools
#   scripts/setup.sh --with-dev  install pytest and the dev extras
#
# The tool is intentionally provider-agnostic about credentials. This script
# never asks for, stores, or prints a key. See docs/packaging.md.
set -euo pipefail
IFS=$'\n\t'

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CHECK_ONLY=0
INSTALL_SYSTEM=1
WITH_OPTIONAL=0
WITH_DEV=0

usage() {
  sed -n '2,11p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

for arg in "$@"; do
  case "$arg" in
    --check) CHECK_ONLY=1 ;;
    --no-system) INSTALL_SYSTEM=0 ;;
    --with-optional) WITH_OPTIONAL=1 ;;
    --with-dev) WITH_DEV=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $arg" >&2; usage >&2; exit 2 ;;
  esac
done

run_doctor() {
  if ! command -v uv >/dev/null 2>&1; then
    echo "uv is not installed. Install it with:" >&2
    echo "  curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
    exit 1
  fi
  uv run --directory "$ROOT" desktop-mcp doctor "$@"
}

if (( CHECK_ONLY )); then
  run_doctor
  exit $?
fi

if (( INSTALL_SYSTEM )); then
  if command -v pacman >/dev/null 2>&1; then
    packages=(python uv python-gobject at-spi2-core grim wtype libnotify rust pkgconf wayland)
    if (( WITH_OPTIONAL )); then
      packages+=(wf-recorder ffmpeg jq)
    fi
    echo "Installing host packages with pacman: ${packages[*]}"
    sudo pacman -S --needed "${packages[@]}"
  elif command -v apt-get >/dev/null 2>&1; then
    packages=(python3 python3-venv python3-gi gir1.2-atspi-2.0 at-spi2-core grim wtype libnotify-bin pkg-config libwayland-dev)
    if (( WITH_OPTIONAL )); then
      packages+=(wf-recorder ffmpeg jq)
    fi
    echo "Installing host packages with apt: ${packages[*]}"
    sudo apt-get update
    sudo apt-get install -y "${packages[@]}"
  elif command -v dnf >/dev/null 2>&1; then
    packages=(python3 python3-gobject at-spi2-core grim wtype libnotify cargo rust pkgconf-pkg-config wayland-devel)
    if (( WITH_OPTIONAL )); then
      packages+=(wf-recorder ffmpeg jq)
    fi
    echo "Installing host packages with dnf: ${packages[*]}"
    sudo dnf install -y "${packages[@]}"
  else
    echo "No supported package manager found." >&2
    echo "Install these host dependencies manually:" >&2
    echo "  python3, PyGObject/Atspi, at-spi2-core, Hyprland, grim, wtype, Rust/Cargo, Wayland development headers," >&2
    exit 1
  fi
fi

# Resolve the current user's rustup before changing the project environment.
export PATH="$HOME/.cargo/bin:$PATH"
if ! command -v rustc >/dev/null 2>&1 || ! command -v cargo >/dev/null 2>&1; then
  echo "Rust/Cargo 1.86+ are required; install with rustup, then rerun." >&2
  exit 1
fi
rust_version="$(rustc --version | cut -d' ' -f2)"
if [[ "$(printf '%s\n' 1.86 "$rust_version" | sort -V | head -1)" != 1.86 ]]; then
  echo "Rust 1.86+ is required; install a current toolchain with rustup, then rerun." >&2
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed. Install it with:" >&2
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
  exit 1
fi

# PyGObject is a host package. The venv must see the system site packages for
# `gi`, so create it explicitly instead of letting `uv sync` pick a plain venv.
if [[ ! -d "$ROOT/.venv" ]]; then
  uv venv --system-site-packages "$ROOT/.venv"
elif ! "$ROOT/.venv/bin/python" -c 'import gi' >/dev/null 2>&1; then
  echo "Recreating .venv with system site packages so gi/Atspi is importable."
  uv venv --allow-existing --system-site-packages "$ROOT/.venv"
fi
sync_args=(--directory "$ROOT")
if (( WITH_DEV )); then
  sync_args+=(--extra dev)
fi
uv sync "${sync_args[@]}"

cargo build --release --locked --manifest-path "$ROOT/native/input/Cargo.toml"

echo
doctor_status=0
run_doctor || doctor_status=$?

cat <<'EOF'

Credentials are supplied by you, not stored by this tool:
  1. export TYPESAFE_API_KEY=...
  2. ~/.config/desktop-mcp/config.json  {"typesafe_api_key": "..."}
  3. TYPESAFE_API_KEY_COMMAND="your-provider read ..."
The command form works with secret-tool, op, pass, or any executable that
prints the key to stdout. See docs/packaging.md.
EOF

exit "$doctor_status"
