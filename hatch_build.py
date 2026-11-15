"""Build the owned pointer companion into the same platform wheel."""
from pathlib import Path
import subprocess
import sysconfig

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if self.target_name != 'wheel':
            return
        if not sysconfig.get_platform().startswith('linux-'):
            raise RuntimeError('desktop-mcp currently supports Linux builds')
        root = Path(self.root)
        manifest = root/'native/input/Cargo.toml'
        subprocess.run(['cargo', 'build', '--release', '--locked', '--manifest-path', str(manifest)],
                       stdin=subprocess.DEVNULL, check=True)
        binary = manifest.parent/'target/release/desktop-mcp-input'
        build_data.setdefault('shared_scripts', {})[str(binary)] = 'desktop-mcp-input'
        build_data['pure_python'] = False
        build_data['tag'] = 'py3-none-' + sysconfig.get_platform().replace('-', '_').replace('.', '_')
