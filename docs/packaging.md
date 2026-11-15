# Packaging

The platform wheel contains the coordinator and `desktop-mcp-input` companion.
The Hatch build hook builds `native/input` with locked Cargo dependencies and
installs the helper beside the environment's Python. Building requires Cargo;
installing a compatible wheel requires pipx and host runtime prerequisites.

Required host capabilities: Hyprland IPC, AT-SPI/PyGObject, Wayland virtual-pointer
v2, grim and wtype. Runtime Python dependencies are declared in `pyproject.toml`.
Pillow supplies contact sheets; wf-recorder supplies
video; FFmpeg supplies media inspection and extraction.

Helper discovery order: `DESKTOP_MCP_INPUT_BINARY`, beside the running Python
interpreter, `desktop-mcp-input` on PATH, then the checkout's release build.
The helper keeps one Wayland connection, accepts bounded JSON pointer commands,
and has no shell/process execution interface. Cargo's build output is ignored
by Git; Cargo.lock is tracked.

Generic `linux_x86_64` wheels retain the build host's glibc requirement and are
local/release assets. Build on each target or produce manylinux wheels before
claiming cross-distribution support. The legacy source-building installer still
needs cached Cargo dependencies for offline use.

Legacy ydotool services and uinput permissions are not used by the new backend.
Existing machine configuration is left unchanged during migration.
