import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from parley import paths

CLI = str(paths.plugin_root() / "bin/parley")


class PrivateHome:
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        env = {
            "HOME": temp.name,
            "XDG_DATA_HOME": str(self.root / "data"),
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_CACHE_HOME": str(self.root / "cache"),
            "XDG_RUNTIME_DIR": temp.name,
            "PIPEWIRE_RUNTIME_DIR": temp.name,
            "PULSE_SERVER": f"unix:{temp.name}/pulse/native",
            "PATH": str(self.bin) + os.pathsep + os.defpath,
            "LANG": "C.UTF-8",
            "GIO_USE_VFS": "local",
        }
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.script("secret-tool", "exit 1")

    def script(self, name, body):
        script = self.bin / name
        script.write_text("#!/bin/sh\n" + body + "\n")
        script.chmod(0o700)
