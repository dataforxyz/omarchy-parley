import json
import os
import subprocess
import sys
import unittest
from dataclasses import fields
from pathlib import Path

from parley import paths
from parley.engines.base import EngineInfo
from support import CLI, PrivateHome

SCRIPTED = str(Path(__file__).with_name("scripted.py"))


class Cli(PrivateHome, unittest.TestCase):
    def cli(self, *args, code=0, stdin=None):
        result = subprocess.run(args, input=stdin, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def test_keys_include_no_material(self):
        secret = os.urandom(24).hex().encode()
        self.script("secret-tool", """
            echo "$@" > "$HOME/arguments"
            env > "$HOME/environment"
            case "$1" in
            store) cat > "$HOME/secret" ;;
            lookup) cat "$HOME/secret" ;;
            clear) rm "$HOME/secret" ;;
            esac
        """)
        for action in ("set", "status", "clear"):
            result = self.cli(CLI, "key", action, "example", "--json",
                              stdin=secret if action == "set" else None)
            self.assertNotIn(secret, result.stdout + result.stderr)
            self.assertNotIn(secret, (self.root / "environment").read_bytes())
            self.assertNotIn(secret, (self.root / "arguments").read_bytes())
            self.assertTrue((self.root / "arguments").read_text().endswith(
                "service parley account example\n"))
            self.assertEqual(json.loads(result.stdout), {"provider": "example",
                             "key": "missing" if action == "clear" else "set"})
        self.script("secret-tool", "cat >&2; exit 1")
        result = self.cli(CLI, "key", "set", "example", "--json", stdin=secret, code=1)
        self.assertNotIn(secret, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)["key"], "unavailable")

    def test_engines(self):
        self.script("secret-tool", "echo test-secret-value")
        result = self.cli(sys.executable, SCRIPTED, "key", "engines", "--json")
        self.assertNotIn(b"test-secret-value", result.stdout + result.stderr)
        paid, free, _ = json.loads(result.stdout)
        self.assertEqual(set(paid), {f.name for f in fields(EngineInfo)} | {"available", "key"})
        self.assertIsNone(paid["available"])
        self.assertEqual(paid["key"], "set")
        self.assertIsNone(free["key"])

    def test_settings_and_sessions(self):
        self.cli(CLI, "settings", "set", "mic=true", "target=es", "--json")
        self.assertTrue(json.loads(self.cli(CLI, "settings", "--json", "get", "mic").stdout))
        self.cli(CLI, "settings", "get", "unknown", "--json", code=3)
        self.cli(CLI, "sessions", "delete", "../", code=2)
        self.assertEqual(json.loads(self.cli(CLI, "sessions", "list", "--json").stdout), [])
        self.cli(CLI, "sessions", "search", "missing", code=3)
        self.assertEqual(json.loads(self.cli(CLI, "status", "--json", code=3).stdout),
                         {"ok": False, "code": "not-running"})

    def test_summon_without_shell(self):
        self.script("omarchy-shell", "printf '%s\\n' \"$@\"")
        result = self.cli(CLI, "start")
        self.assertEqual(result.stdout.decode().splitlines(),
                         ["shell", "summon", paths.PLUGIN_ID, '{"action":"start"}'])
