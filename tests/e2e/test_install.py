"""Install with Omarchy's own commands, caption a call in its real shell, then remove."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
ROOT = TESTS.parent
sys.path.insert(0, str(TESTS / "core"))
from private_audio import PrivateAudio, terminate

OMARCHY = Path("/usr/share/omarchy")
ID = "dataforxyz.parley"
PICTURE = os.environ.get("PARLEY_SCREENSHOT")  # optional path, read before the home is made private
TOOLS = ("sway", "swaymsg", "quickshell", "qs", "grim", "git", "omarchy-plugin-add", "omarchy-plugin-remove")


@unittest.skipUnless((OMARCHY / "shell").exists() and all(map(shutil.which, TOOLS)), "Omarchy and headless sway required")
class Install(PrivateAudio, unittest.TestCase):
    def sh(self, *args, **options):
        done = subprocess.run(args, capture_output=True, text=True, timeout=60, **options)
        self.assertEqual(done.returncode, 0, f"{args}\n{done.stdout}\n{done.stderr}\n{self.log.read_text()[-3000:]}")
        return done.stdout.strip()

    def spawn(self, *args):
        with self.log.open("ab") as log:
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        self.addCleanup(terminate, proc)

    def desktop(self):
        """A real Omarchy shell on a screen, bus, home and sound server of its own."""
        config = self.root / ".config/omarchy"
        config.mkdir(parents=True)
        self.shell_config = config / "shell.json"
        self.shell_config.write_text(json.dumps({"version": 1, "plugins": [], "bar": {
            "position": "top", "background": "solid", "layout": {"left": [], "center": [], "right": []}}}))
        theme = self.root / ".local/state/omarchy/current/theme"
        theme.mkdir(parents=True)
        for file in (OMARCHY / "themes/tokyo-night").glob("*.toml"):
            shutil.copy(file, theme)
        sway = self.root / "sway.conf"
        sway.write_text("output HEADLESS-1 mode 1280x800\ndefault_border none\n")
        os.environ.update(
            XDG_CONFIG_HOME=str(self.root / ".config"), OMARCHY_PATH=str(OMARCHY),
            WLR_BACKENDS="headless", WLR_LIBINPUT_NO_DEVICES="1", WLR_RENDERER="pixman",
            QT_QUICK_BACKEND="software", QT_QPA_PLATFORM="wayland",
            DBUS_SYSTEM_BUS_ADDRESS=f"unix:path={self.root}/no-system-bus")
        self.spawn("sway", "-c", str(sway))
        os.environ["SWAYSOCK"] = str(self.wait_for(lambda: next(self.root.glob("sway-ipc.*.sock"), None)))
        os.environ["WAYLAND_DISPLAY"] = self.wait_for(
            lambda: next((p.name for p in self.root.glob("wayland-*") if p.is_socket()), None))
        self.spawn("quickshell", "--no-color", "-p", str(OMARCHY / "shell"))
        self.wait_for(lambda: subprocess.run(["omarchy-shell", "shell", "ping"], capture_output=True).returncode == 0)

    def repository(self):
        """What a user would clone, from the files as they are now."""
        source = self.root / "source"
        files = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "-co", "--exclude-standard"],
                               capture_output=True, check=True).stdout.decode().split("\0")
        for name in filter(None, files):
            if (ROOT / name).is_file():
                (source / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, source / name)
        git = ("git", "-C", str(source), "-c", "user.name=Test", "-c", "user.email=test@example.invalid")
        self.sh("git", "init", "-q", str(source))
        self.sh(*git, "add", "-A")
        self.sh(*git, "commit", "-qm", "Test")
        return f"file://{source}"

    def running(self):
        """Programs started from this private home, such as the engine and its recorders."""
        mine = f"XDG_RUNTIME_DIR={self.root}".encode()
        names = []
        for proc in Path("/proc").glob("[0-9]*"):
            try:
                if mine in (proc / "environ").read_bytes().split(b"\0"):
                    names.append((proc / "cmdline").read_bytes().replace(b"\0", b" ").decode())
            except OSError:
                continue
        return [n for n in names if "bin/parley" in n or n.startswith("parec") and "mic_a" not in n]

    def test_install_call_remove(self):
        self.log = self.root / "desktop.log"
        self.log.touch()
        server = subprocess.Popen([sys.executable, TESTS / "cloud/fake.py"], stdout=subprocess.PIPE, text=True)
        self.addCleanup(server.stdout.close)
        self.addCleanup(terminate, server)
        os.environ["PARLEY_OPENAI_BASE"] = f"http://127.0.0.1:{int(server.stdout.readline())}"
        self.script("secret-tool", "echo test-key")
        self.desktop()
        self.sh("omarchy-plugin-add", self.repository(), "--enable", "--yes")
        plugin = self.root / ".config/omarchy/plugins" / ID
        parley = str(plugin / "bin/parley")
        self.assertIn(ID, self.shell_config.read_text())

        self.sh(parley, "settings", "set", "setupDone=true", "engine=openai-live")
        self.assertFalse(self.running())
        self.sh(parley, "start")
        self.wait_for(lambda: '"listening"' in subprocess.run(
            [parley, "status", "--json"], capture_output=True, text=True, timeout=30).stdout)
        subprocess.run(["paplay", "--device=a", str(TESTS / "fixtures/es-phone-call.wav")], check=True, timeout=90)
        self.sh(parley, "open")
        self.assertEqual(sum("bin/parley engine" in n for n in self.running()), 1)
        self.assertIn('"Parley"', self.sh("swaymsg", "-rt", "get_tree"))
        if PICTURE:
            self.sh("grim", PICTURE)
        self.sh("omarchy-shell", "shell", "hide", ID)
        self.wait_for(lambda: not self.running())
        saved = json.loads(self.sh(parley, "sessions", "list", "--json"))
        self.assertEqual(len(saved), 1)
        text = next((self.root / "data/parley/sessions").glob("*/transcript.txt")).read_text()
        self.assertIn("quince de enero", text)
        self.assertIn("January fifteenth", text)

        # Removing it during a call must stop the call too.
        self.sh(parley, "start")
        self.wait_for(lambda: len(self.running()) > 1)
        self.sh("omarchy-plugin-remove", ID, "--yes")
        self.wait_for(lambda: not self.running())
        self.assertFalse(plugin.exists())
        self.assertNotIn(ID, self.shell_config.read_text())
        self.assertEqual(self.sh("omarchy-shell", "shell", "ping"), "ok")
        log = self.log.read_text()
        self.assertNotIn("test-key", log)
        # Quickshell says this of every plugin a user installs.
        self.assertFalse([line for line in log.splitlines() if ID in line and "WARN" in line
                          and "is outside of the config folder" not in line])


if __name__ == "__main__":
    unittest.main()
