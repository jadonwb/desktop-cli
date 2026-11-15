"""Exercise installer branches with synthetic tools; no packages are installed."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


def executable(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/bash\n" + text)
    path.chmod(0o755)


def run_script(script, env, *args):
    return subprocess.run(["/bin/bash", str(script), *args], env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=10)


@pytest.mark.parametrize("manifest", ["format=1\n", "udev_rule_created=1\n"])
def test_release_dry_run_skips_native_tools_and_accepts_old_manifest(tmp_path, manifest):
    release = tmp_path / "release"
    release.mkdir()
    installer = release / "install.sh"
    shutil.copyfile(ROOT / "scripts/install.sh", installer)
    native = release / "native/input"
    native.mkdir(parents=True)
    (native / "Cargo.toml").touch()
    wheel = release / "desktop_mcp-0.1.4-py3-none-any.whl"
    wheel.touch()
    wheelhouse = release / "wheelhouse"
    wheelhouse.mkdir()
    prefix = tmp_path / "install"
    prefix.mkdir()
    (prefix / ".desktop-mcp-install").write_text(manifest)
    tools = tmp_path / "tools"
    marker = tmp_path / "native-called"
    for tool in ("cargo", "rustc"):
        executable(tools / tool, f'touch "{marker}"; exit 99\n')
    python = tools / "fixture-python"
    executable(python, f'case "$*" in *"import gi"*) exit 0;; esac\nexec "{sys.executable}" "$@"\n')
    env = {**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"}
    result = run_script(installer, env, "--dry-run", "--offline", "--skip-packages",
                        "--prefix", str(prefix), "--bin-dir", str(tmp_path / "bin"),
                        "--python", str(python))
    assert result.returncode == 0, result.stderr
    assert not marker.exists()
    assert str(prefix / "venv/bin/desktop-mcp-input") in result.stdout
    assert (prefix / ".desktop-mcp-install").read_text() == manifest
    assert not (prefix / "venv").exists()


def test_native_preflight_prefers_target_rustup_and_cache(tmp_path):
    source = (ROOT / "scripts/install.sh").read_text()
    section = source[source.index("# Native builds"):source.index('\nPY=""')]
    home = tmp_path / "target-home"
    log = tmp_path / "tools.log"
    executable(home / ".cargo/bin/rustc",
               '[[ -z "${RUSTUP_TOOLCHAIN+x}${RUSTFLAGS+x}${CARGO_BUILD_TARGET+x}" ]] || exit 98\n'
               '[[ "$TMPDIR" == /tmp ]] || exit 97\n'
               'echo "rustc 1.86.0 (fixture)"\n')
    executable(home / ".cargo/bin/cargo",
               f'printf "%s|%s|%s\\n" "$HOME" "$CARGO_HOME" "$*" >> "{log}"\n')
    root_tools = tmp_path / "root-tools"
    executable(root_tools / "rustc", 'echo "rustc 1.75.0 (fixture)"\n')
    executable(root_tools / "cargo", 'exit 99\n')
    native = tmp_path / "native/input"
    native.mkdir(parents=True)
    (native / "Cargo.toml").touch()
    (native / "Cargo.lock").touch()
    (native / "src").mkdir()
    (native / "src/main.rs").touch()
    harness = tmp_path / "preflight.sh"
    harness.write_text('set -euo pipefail\n'
                       'as_target() { "$@"; }\n'
                       'die() { echo "$*" >&2; exit 1; }\n'
                       'DRY_RUN=0\nOFFLINE=yes\nTARGET_USER=fixture\n' + section)
    result = run_script(harness, {**os.environ, "TARGET_HOME": str(home),
                                 "SCRIPT_DIR": str(tmp_path),
                                 "TMPDIR": "/root/unusable-temp",
                                 "RUSTUP_TOOLCHAIN": "unavailable-root-toolchain",
                                 "RUSTFLAGS": "invalid-root-flags",
                                 "CARGO_BUILD_TARGET": "invalid-root-target",
                                 "PATH": f"{root_tools}:{os.environ['PATH']}"})
    assert result.returncode == 0, result.stderr
    calls = log.read_text()
    assert f"{home}|{home}/.cargo|--version" in calls
    assert "metadata --offline --locked" in calls
    assert 'native_tool cargo "${cargo_args[@]}"' in source


def test_native_preflight_checks_sources_as_target_before_toolchain(tmp_path):
    source = (ROOT / "scripts/install.sh").read_text()
    section = source[source.index("# Native builds"):source.index('\nPY=""')]
    native = tmp_path / "native/input"
    native.mkdir(parents=True)
    (native / "Cargo.toml").touch()
    harness = tmp_path / "preflight.sh"
    # Simulate a target identity denied access to the release by its parent.
    harness.write_text('set -euo pipefail\n'
                       'as_target() { printf "target check: %s\\n" "$*" >&2; return 1; }\n'
                       'die() { echo "$*" >&2; exit 1; }\n'
                       'DRY_RUN=0\nOFFLINE=no\nTARGET_USER=fixture\n' + section)
    result = run_script(harness, {**os.environ, "TARGET_HOME": str(tmp_path),
                                 "SCRIPT_DIR": str(tmp_path)})
    assert result.returncode == 1
    assert "test -r" in result.stderr
    assert "native source is unreadable by fixture" in result.stderr
    assert "rustc --version" not in result.stderr


@pytest.mark.parametrize("version", [None, "1.75.0"])
def test_setup_rejects_missing_or_old_rust_before_venv_changes(tmp_path, version):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    setup = scripts / "setup.sh"
    shutil.copyfile(ROOT / "scripts/setup.sh", setup)
    tools = tmp_path / "tools"
    tools.mkdir()
    for command in ("dirname", "cut", "sort", "head"):
        (tools / command).symlink_to(shutil.which(command))
    marker = tmp_path / "uv-called"
    executable(tools / "uv", f'/usr/bin/touch "{marker}"; exit 99\n')
    if version:
        executable(tools / "rustc", f'echo "rustc {version} (fixture)"\n')
        executable(tools / "cargo", 'exit 0\n')
    result = run_script(setup, {**os.environ, "HOME": str(tmp_path / "home"),
                               "PATH": str(tools)}, "--no-system")
    assert result.returncode == 1
    assert "1.86+" in result.stderr
    assert not marker.exists()
    assert not (tmp_path / ".venv").exists()
