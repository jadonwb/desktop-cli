# Convenient distribution for personal Omarchy desktops

Research date: 2026-11-14. Status: recommendation; packaging changes are not
implemented by this investigation.

## Decision

Use one versioned Python distribution containing the coordinator and prebuilt
Linux input helper, installed per-user with pipx and the distribution's Python.
Keep host desktop libraries/tools as explicit one-time prerequisites. Publish
wheels as release assets first; a uniquely named PyPI project is optional.

Proposed install after the bundled wheel exists:

```sh
pipx install --python /usr/bin/python3 --system-site-packages '<release-wheel-url>'
desktop-mcp doctor
```

The current pure-Python wheel omits the helper and does not yet provide this
complete installation. `desktop-mcp` on PyPI currently belongs to an unrelated
Windows desktop-control server (version 0.1.1 when checked). A future package
needs a unique distribution name; its console command can remain `desktop-mcp`.
Do not recommend a bare `pipx install desktop-mcp` for this repository.

A unique PyPI name gives the cleanest continuing `pipx upgrade <name>` flow.
Versioned release URLs are a useful first delivery step; document replacing the
installed wheel with the next URL explicitly. Arch Python minor-version updates
can require recreating the pipx environment with the current system interpreter
so its system PyGObject matches again. Include that recovery path in the short
installation guide rather than building another environment manager.

## Verified target constraints

Read-only SSH inspection of ws205: Ubuntu 24.04.5, x86_64, Python 3.12.3,
glibc 2.39, pipx 1.4.3. System Python successfully imports gi and Atspi.
Hyprctl, wtype, grim, FFmpeg and wf-recorder are available; uv and
wf-recorder are absent. Its installed pipx exposes both `--python` and
`--system-site-packages`. No installation or desktop actions were performed.

PyGObject is an OS-linked dependency. Using the distro interpreter and exposing
system site packages avoids compiling a second PyGObject inside the tool's
environment. Install `python-gobject` on Arch, or `python3-gi`,
`gir1.2-atspi-2.0` and `at-spi2-core` on Ubuntu as needed. These are host
prerequisites, not wheels that pipx can install through pacman/apt.

The current Rust helper has no Python extension ABI. Locally, `ldd` lists libc
and libgcc_s, and readelf's highest required GLIBC version is 2.34, below
ws205's 2.39. This is encouraging, not a remote execution test or a permanent
compatibility guarantee. Build release wheels on the oldest supported baseline,
inspect their ELF requirements, and smoke-test on both desktops. Avoid copying
an arbitrary rolling-Arch binary and assuming portability.

## Options compared

| Option | Fit for these machines | Decision |
| --- | --- | --- |
| pipx + wheel with bundled helper | Shared install/upgrade/uninstall lifecycle; supports system gi | Primary |
| uv tool / uvx | Convenient isolation, but current tool-install CLI lacks system-site-packages; isolated PyGObject needs extra build/runtime setup | Defer; explicit uv venv remains possible |
| Existing custom installer | Reimplements environments, wrappers, manifests, toolchain/cache checks and system mode | Retain until replacement verified; simplify after migration approval |
| PKGBUILD/AUR | Good native Arch integration; separate Ubuntu solution still needed | Optional later, if actually used |
| .deb/PPA | Good managed Ubuntu deployment; requires extra packaging/repository/dependency work | Defer for two personal machines |
| PyInstaller/AppImage | Can bundle more runtime, but adds GI/typelib handling, native compatibility and frozen-build testing | Defer unless Python installation proves a real problem |
| Flatpak/container | Desktop control needs host D-Bus, compositor, accessibility and executable access | Poor default fit; access plumbing adds complexity |

Official uv documentation currently exposes system-site-packages for `uv venv`,
not `uv tool install`. Switching the user to another manager does not solve the
GI/native-helper packaging boundary.

## Smallest packaging change

Keep Hatchling unless a prototype demonstrates that another backend is simpler.
Its wheel build hook supports forced inclusion/shared scripts and explicit
platform metadata. Compile the helper at release-build time and include it in
the wheel; verify executable permissions and discovery in an installed pipx
environment. Existing discovery already checks beside the Python interpreter.
Package-private binary lookup is another option if shared-script installation
proves awkward. Prefer the wheel's bundled helper over an unrelated PATH binary.

Use correct Linux/architecture wheel tags, not `py3-none-any` with an ELF file
hidden inside. The binary's lack of Python linkage makes a cross-Python wheel
possible; tags must still describe actual platform compatibility. An audited
manylinux build is the appropriate route for a glibc Linux wheel on public
PyPI; generic `linux_x86_64` wheels can be distributed as release assets but
PyPI rejects that tag. Neither manylinux compliance nor upload readiness has
been established for the current build by this research.
Start with x86_64 for the inspected machines; add aarch64 when there is a user.

Alternative supported tooling exists: setuptools-rust provides `RustBin`, and
maturin provides binary wheels. Changing backend is optional. Shipping a second
helper package introduces another version boundary; one wheel is simpler here.

## Production scope

Support the actual two environments explicitly. Require clean installation,
upgrade/uninstall, startup/doctor and live synthetic mission tests on each.
Publish versioned artifacts, source/license/project metadata, dependency policy
and checksums. Keep credentials external and stdio free of non-protocol output.
Use a deterministic launch command in the graphical user session. A public
registry listing is distribution/discovery, not certification of production
safety or Omarchy endorsement.

Production readiness remains incomplete independently of distribution.
Execution-safety re-review `art_8f911bf3` reports outstanding completion/binding,
cancellation, paused-finalization/lease, resume,
restoration and capture-contract defects. The pipeline benchmark should turn
these into failing regression cases before a production release. A convenient
wheel changes installation, not these runtime guarantees.

Defer a root installer, OS services, PPA, AUR publishing, offline wheelhouse
matrix, universal Linux support and frozen-runtime builds until an actual need
justifies each. Preserve existing install paths until migration is approved;
research does not authorize deleting user installations or packaging files.

## Sources

- pipx flag implementation: https://github.com/pypa/pipx/blob/main/src/pipx/main.py
  (`_add_pip_venv_args`); flags also verified on ws205 itself.
- uv tools: https://docs.astral.sh/uv/guides/tools/ and
  https://docs.astral.sh/uv/reference/cli/
- PyGObject system versus pip prerequisites:
  https://pygobject.gnome.org/getting_started.html
- Hatch build hooks and wheel metadata:
  https://hatch.pypa.io/latest/plugins/build-hook/reference/ and
  https://hatch.pypa.io/latest/plugins/builder/wheel/
- Rust executable packaging:
  https://setuptools-rust.readthedocs.io/en/latest/ and
  https://www.maturin.rs/bindings.html#bin
- Platform wheel compatibility:
  https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/
- Public PyPI Linux tag restriction:
  https://discuss.python.org/t/pypi-rejecting-linux-x86-64-platform-wheels-now/68276
  and https://github.com/pypa/manylinux
- PyInstaller glibc limitation:
  https://pyinstaller.org/en/stable/usage.html#making-gnu-linux-apps-forward-compatible
- Flatpak host access policy:
  https://docs.flatpak.org/en/latest/sandbox-permissions.html
- PyPI name check: https://pypi.org/pypi/desktop-mcp/json

## Model-facing MCP contract

Official source review is recorded in `art_5b477b84`. Primary verification
confirmed the official blog's warning that hosts may not inject server
instructions, the low-level Python SDK's explicit statement that advertised
schemas are not applied automatically, and the specification's input-validation
requirement.

Recommended minimal changes, not implemented in this research pass:

1. Keep one tool. Put `run` first in the `op` documentation, include a tiny
   valid `App:/1./Expect:` example in the tool/schema description, and describe
   `status`, `cancel` and `resume` beside it. The primary call should work from
   the listed tool alone. Current `op` help emphasizes primitives despite the
   mission workflow; 44 top-level properties obscure the eight lifecycle fields.
2. Shorten server instructions to cross-cutting evidence, lease, permission and
   uncertainty rules. Keep extended examples and advanced operations in docs.
   Safety behavior must be enforced by code, with instructions explaining it.
3. Validate requests against the advertised schema before dispatch. The current
   low-level handler does not apply it; an unknown argument can be ignored even
   with `additionalProperties: false`. Return actionable validation errors.
4. Declare the SDK major actually used (`mcp>=2,<3`), give unknown tools the
   appropriate protocol error, and sanitize unexpected internal exception text.
5. Check bounded concurrency, request/run storage and per-run budgets against
   the specification's access-control/rate-limiting requirement. A one-user local
   server needs explicit bounds, not distributed rate-limit infrastructure.

Keep JSON text results and explicit run handles initially. Structured output,
MCP Tasks, tool splitting, a large conditional schema and registry publishing
are optional follow-ups when a concrete client need appears. An MCP Registry
listing hosts discovery metadata; it does not supply a native helper, install
desktop dependencies or certify production safety. Publishing to a uniquely
named PyPI project is a distribution choice separate from registry discovery.

The parallel MCP researcher observed the current SDK exposing instructions in
an in-process client. The actual user host's instruction injection was not
tested. Test a tool-only discovery/mission submission with the host before
depending on instructions. No production compliance claim is made here.

Official references:

- Tool schema, errors, input validation and explicit state handles:
  https://modelcontextprotocol.io/specification/2026-07-28/server/tools
- Instructions guidance:
  https://blog.modelcontextprotocol.io/posts/2025-11-03-using-server-instructions/
- Low-level SDK boundary behavior:
  https://py.sdk.modelcontextprotocol.io/whats-new/
- Registry scope: https://modelcontextprotocol.io/registry/quickstart
