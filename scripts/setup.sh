#!/usr/bin/env bash
# Set up desktop-mcp on a supported Linux desktop.
#
#   scripts/setup.sh            install host packages, create the venv, run doctor
#   scripts/setup.sh --check    only run the doctor (no changes)
#   scripts/setup.sh --no-system  skip host package installation
#   scripts/setup.sh --with-optional  include terminal/editor helpers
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
    packages=(python uv python-gobject at-spi2-core grim wtype ydotool imagemagick libnotify)
    if (( WITH_OPTIONAL )); then
      packages+=(wezterm tmux neovim jq)
    fi
    echo "Installing host packages with pacman: ${packages[*]}"
    sudo pacman -S --needed "${packages[@]}"
  elif command -v apt-get >/dev/null 2>&1; then
    packages=(python3 python3-gi gir1.2-atspi-2.0 at-spi2-core grim wtype ydotool imagemagick libnotify-bin)
    if (( WITH_OPTIONAL )); then
      packages+=(wezterm tmux neovim jq)
    fi
    echo "Installing host packages with apt: ${packages[*]}"
    sudo apt-get update
    sudo apt-get install -y "${packages[@]}"
  elif command -v dnf >/dev/null 2>&1; then
    packages=(python3 python3-gobject at-spi2-core grim wtype ydotool ImageMagick libnotify)
    if (( WITH_OPTIONAL )); then
      packages+=(wezterm tmux neovim jq)
    fi
    echo "Installing host packages with dnf: ${packages[*]}"
    sudo dnf install -y "${packages[@]}"
  else
    echo "No supported package manager found." >&2
    echo "Install these host dependencies manually:" >&2
    echo "  python3, PyGObject/Atspi, at-spi2-core, Hyprland, grim, wtype, ydotool, ImageMagick" >&2
    exit 1
  fi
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

# ydotool needs its user daemon and /dev/uinput access.
if command -v systemctl >/dev/null 2>&1; then
  systemctl --user enable --now ydotool.service 2>/dev/null || true
fi
if ! id -nG "${USER:-$(id -un)}" | tr ' ' '\n' | grep -qx input; then
  echo
  echo "WARN: ${USER:-$(id -un)} is not in the 'input' group."
  echo "      ydotool needs /dev/uinput access. Run:"
  echo "        sudo usermod -aG input ${USER:-$(id -un)}"
  echo "      then log out and back in."
fi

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
