# ydotool 1.0.4 backport for Ubuntu 24.04

Ubuntu 24.04 ships ydotool 0.1.8, whose CLI cannot do the pointer, scroll, and
drag calls desktop-mcp uses. This directory provides ydotool 1.0.4 for noble.

## Binary backport (recommended first install)

`ydotool_1.0.4-3_amd64.deb` is the official Ubuntu 26.04 package. Its control
metadata requires only:

```text
init-system-helpers (>= 1.52)
libc6 (>= 2.34)
```

Ubuntu 24.04 has init-system-helpers 1.66 and libc6 2.39, so the binary is
dependency-compatible. It contains `/usr/bin/ydotool`, `/usr/bin/ydotoold`,
`/usr/lib/systemd/user/ydotool.service`, and
`/usr/lib/udev/rules.d/80-uinput.rules`.

Install:

```sh
sudo apt-get install -y ./ydotool_1.0.4-3_amd64.deb
ydotool --version 2>/dev/null || dpkg-query -W -f='${Version}\n' ydotool
```

The package `Breaks/Replaces: ydotoold (<< 1.0.4-1)`, so it removes the old
0.1.8 `ydotoold` package.

The release installer detects this `.deb` in `dist/ydotool-backport/` and
installs it automatically on Ubuntu 24.04.

## Rebuild on noble (source backport)

No Docker is required. On Ubuntu 24.04:

```sh
sudo apt-get install -y build-essential cmake debhelper pkgconf scdoc dpkg-dev fakeroot
./build.sh --native
```

The result is `out/ydotool_1.0.4-3+noble1_amd64.deb`, built against noble's
libc and stdlib. Install it with:

```sh
sudo apt-get install -y out/ydotool_1.0.4-3+noble1_amd64.deb
```

`./build.sh --native --install` builds and installs in one step. The script
fetches and verifies the pinned source files, extracts them, adds a noble
changelog entry, and runs `dpkg-buildpackage -us -uc -b`.

## Docker (optional)

If Docker is available and accessible to your user:

```sh
./build.sh --docker
```

This runs the same native build inside `ubuntu:24.04` and writes the `.deb` to
`out/`. It is optional; the binary backport and native build both work without
Docker.

## Source

Pinned files from the Ubuntu archive:

```text
http://archive.ubuntu.com/ubuntu/pool/universe/y/ydotool/ydotool_1.0.4-3_amd64.deb
http://archive.ubuntu.com/ubuntu/pool/universe/y/ydotool/ydotool_1.0.4-3.dsc
http://archive.ubuntu.com/ubuntu/pool/universe/y/ydotool/ydotool_1.0.4-3.debian.tar.xz
http://archive.ubuntu.com/ubuntu/pool/universe/y/ydotool/ydotool_1.0.4.orig.tar.gz
```

`SHA256SUMS` pins them. `scripts/fetch-ydotool-backport.sh` downloads and
verifies them. ydotool is AGPL-3.0-or-later; the source package is included so
the binary can be rebuilt.

## Verify

```sh
./build.sh --prepare-only
# prints the extracted source path and the noble changelog entry
dpkg-deb -f out/ydotool_1.0.4-3+noble1_amd64.deb Package Version Depends
```
