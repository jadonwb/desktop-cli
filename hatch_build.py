"""Build the Wayland virtual-pointer helper into the platform wheel."""
from pathlib import Path
import subprocess
import sysconfig

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if self.target_name != "wheel":
            return
        if not sysconfig.get_platform().startswith("linux-"):
            raise RuntimeError("desktop-cli supports Linux only")
        root = Path(self.root)
        manifest = root / "native/input/Cargo.toml"
        subprocess.run(
            ["cargo", "build", "--release", "--locked", "--manifest-path", str(manifest)],
            stdin=subprocess.DEVNULL,
            check=True,
        )
        binary = manifest.parent / "target/release/desktop-input"
        build_data.setdefault("shared_scripts", {})[str(binary)] = "desktop-input"
        build_data["pure_python"] = False
        build_data["tag"] = "py3-none-" + sysconfig.get_platform().replace("-", "_").replace(".", "_")
