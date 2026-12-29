"""Drive actual Qt windows in an isolated headless compositor."""
import json
import os
import re
import shutil
import subprocess
import time
import unittest

from harness import display, ROOT, PLUGIN, OMARCHY


class Plugin(unittest.TestCase):
    def test_catalogs(self):
        catalogs = [json.loads((ROOT / "i18n" / f"{locale}.json").read_text()) for locale in ("en", "es")]
        self.assertEqual(catalogs[0].keys(), catalogs[1].keys())
        for key, value in catalogs[0].items():
            self.assertTrue(catalogs[1][key])
            self.assertCountEqual(re.findall(r"%\d", value), re.findall(r"%\d", catalogs[1][key]))
        for code in ("no-key bad-key no-credit rate-limited network no-audio-device engine-refused "
                     "not-set-up unsupported-language already-running internal").split():
            self.assertIn("error." + code, catalogs[0])
        self.assertIn("overloaded", catalogs[0])
        for path in [*ROOT.glob("*.qml"), *(ROOT / "ui").glob("*.qml")]:
            for key in re.findall(r'\.t\("([^"]+)"[),]', path.read_text()):
                self.assertIn(key, catalogs[0], path)

    def test_shared_text_sinks(self):
        qml = [*ROOT.glob("*.qml"), *(ROOT / "ui").glob("*.qml")]
        sinks = []
        for path in qml:
            source = path.read_text()
            self.assertNotIn("Text.AutoText", source)
            self.assertNotIn("Text.RichText", source)
            for line in source.splitlines():
                if "tooltipText:" in line:
                    self.assertIn("Data.neutral(", line)
                    sinks.append(path.name)
                self.assertNotIn("showTooltip(", line)
                self.assertNotIn("execDetached(", line)
                self.assertNotIn("bar.run(", line)
        self.assertCountEqual(sinks, ["Tool.qml", "BarWidget.qml"])
        self.assertIn("text: Data.neutral(label)", (ROOT / "ui/Tool.qml").read_text())
        self.assertIn("textFormat: Text.PlainText", (ROOT / "ui/Label.qml").read_text())
        self.assertIn("textFormat: TextEdit.PlainText", (ROOT / "ui/Pane.qml").read_text())

    @unittest.skipUnless(shutil.which("omarchy") and shutil.which("qmllint"), "Omarchy tools required")
    def test_manifest_and_syntax(self):
        subprocess.run(["omarchy", "plugin", "validate", str(ROOT)], check=True,
                       env={**os.environ, "OMARCHY_PATH": str(OMARCHY)})
        subprocess.run(["qmllint", *ROOT.glob("*.qml"), *(ROOT / "ui").glob("*.qml")], check=True)


tools = ("sway", "swaymsg", "qs", "quickshell", "wtype", "grim", "wl-paste")


@unittest.skipUnless((OMARCHY / "shell").exists() and all(map(shutil.which, tools)), "Omarchy and headless sway required")
class Window(unittest.TestCase):
    def test_long_call(self):
        with display("long") as d:
            self.assertEqual(4200, d.state()["count"])
            d.pointer(140, 212, "press button4")
            source, target = d.state()["panes"]
            self.assertFalse(source["following"])
            self.assertTrue(target["following"])
            d.probe("update")
            time.sleep(.1)
            after = d.state()["panes"][0]
            self.assertEqual((source["index"], source["offset"]), (after["index"], after["offset"]))
            self.assertEqual(4200, d.state()["count"])
            d.click("Back to live")
            d.until(lambda s: s["panes"][0]["end"] and s["panes"][0]["following"])
            d.keys("Home")
            d.until(lambda s: s["panes"][0]["index"] == 0)
            d.keys("Page_Down")
            d.until(lambda s: s["panes"][0]["index"] > 0)
            d.keys("End")
            d.until(lambda s: s["panes"][0]["end"])
            d.pointer(477, 570, "press button1")
            d.pointer(477, 240)
            d.pointer(477, 240, "release button1")
            self.assertLess(d.state()["panes"][0]["index"], 3500)
            d.keys("Home")
            d.until(lambda s: s["panes"][0]["index"] == 0)
            d.pointer(76, 100, "press button1")
            d.pointer(318, 239)
            d.pointer(318, 239, "release button1")
            d.keys("c", ctrl=True)
            state = d.until(lambda s: s["notice"] == "copied")
            self.assertTrue(state["panes"][0]["selected"])
            self.assertIn("viernes?\n\nYa terminamos", d.clipboard())
            d.keys("a", ctrl=True)
            d.until(lambda s: s["panes"][0]["last"] == s["count"] - 1)
            d.keys("c", ctrl=True)
            d.wait(lambda: len(d.clipboard().split("\n\n")) == state["count"])

    def test_divider_and_zoom(self):
        with display() as d:
            d.pointer(490, 330, "press button1")
            d.pointer(670, 330)
            d.pointer(670, 330, "release button1")
            state = d.state()
            self.assertGreater(state["settings"]["split"], .67)
            self.assertGreater(state["panes"][0]["width"], 650)
            d.keys("Left")
            self.assertLess(d.state()["settings"]["split"], state["settings"]["split"])
            x = d.state()["panes"][0]["width"] + 6
            for _ in range(2):
                d.pointer(x, 265, "press button1", "release button1")
            d.until(lambda s: s["settings"]["split"] == .5)
            d.click("Hide Original")
            self.assertEqual(980, d.state()["panes"][0]["width"])
            d.click("Show both panes")
            d.click("Pane layout · Fit to window")
            d.keys("Down", "Return")
            d.until(lambda s: s["settings"]["layout"] == "rows")
            self.assertEqual(980, d.state()["panes"][0]["width"])
            d.keys("equal", ctrl=True)
            d.until(lambda s: s["settings"]["textSize"] == 17)
            d.spawn("wtype", "-M", "ctrl", "-s", "30000")
            time.sleep(.15)
            d.pointer(90, 141, "press button4")
            d.until(lambda s: s["settings"]["textSize"] == 18)
            d.wait(lambda: (d.work / "prefs").exists() and json.loads((d.work / "prefs").read_text())["textSize"] == 18)

    def test_key_and_configuration(self):
        with display("first", "940x600", theme="catppuccin-latte") as d:
            self.assertTrue(d.state()["setup"])
            self.assertFalse(d.state()["settings"]["insights"])
            d.click("Paste your OpenAI API key")
            d.keys(text="test-only")
            d.keys("Return")
            d.until(lambda s: s["phase"] == "listening")
            self.assertTrue((d.work / "saved").exists())
            self.assertNotIn("test-only", str(d.calls()) + d.log.read_text())
            d.click("source")
            d.keys(text="fran")
            d.keys("Return")
            d.until(lambda s: s["settings"]["source"] == "fr")
            d.click("source")
            d.keys(text="japan")
            d.keys("Return")
            d.until(lambda s: s["problem"] == "unsupported-language" and s["settings"]["source"] == "fr")
            self.assertEqual("listening", d.state()["phase"])
            d.click("Dismiss")
            d.click("mode")
            d.keys("Down", "Return")
            d.until(lambda s: s["settings"]["mode"] == "transcribe" and len(s["panes"]) == 1)
            d.keys("m", ctrl=True)
            d.keys("i", ctrl=True)
            d.click("Connect an agent")
            state = d.until(lambda s: s["notice"] == "promptCopied")
            self.assertIn("Follow along", d.clipboard())
            commands = [row["command"] for row in d.calls() if "command" in row]
            for key, value in (("source", "fr"), ("mode", "transcribe"), ("mic", True), ("insights", True)):
                self.assertIn({"cmd": "configure", key: value}, commands)
            d.probe("again")
            self.assertEqual(1, d.calls().count({"args": ["engine"]}))
            d.keys("w", ctrl=True)
            d.wait(lambda: {"command": {"cmd": "stop"}} in d.calls())

    def test_local_setup(self):
        with display("first") as d:
            d.click("engine")
            d.keys("Down", "Down", "Down", "Return")
            d.wait(lambda: any(b["name"] == "Download" and b["enabled"] for b in d.tools()))
            self.assertFalse((d.work / "installed").exists())
            d.click("Download")
            d.until(lambda s: s["installing"] and s["progress"] > 0)
            d.click("Cancel")
            d.until(lambda s: not s["installing"])
            self.assertFalse((d.work / "installed").exists())
            d.click("Download")
            d.until(lambda s: s["installed"])
            d.click("Remove")
            self.assertTrue((d.work / "installed").exists())
            d.click("Remove")
            d.until(lambda s: not s["installed"])

    def test_saved_session(self):
        with display("history", "820x550", theme="catppuccin") as d:
            d.keys(text="plaza")
            d.until(lambda s: s["history"] == 1)
            d.keys("Return")
            d.until(lambda s: s["page"] == "archive")
            d.click("Copy entire pane")
            self.assertIn("¿Cómo vamos", d.clipboard())
            d.keys("Escape")
            d.until(lambda s: s["page"] == "history" and not s["fetching"])
            d.click("Delete")
            self.assertNotIn("delete", str(d.calls()))
            d.click("Delete")
            d.until(lambda s: s["history"] == 0)
            self.assertEqual("", d.state()["problem"])
            self.assertIn("delete", str(d.calls()))

    def test_crash_and_markup(self):
        with display("crash", "420x260", language="es") as d:
            d.until(lambda s: s["phase"] == "error" and s["problem"] == "crashed")
            d.probe("again")
            d.wait(lambda: d.calls().count({"args": ["engine"]}) == 2)
        with display("markup") as d:
            d.click("Copy entire pane")
            state = d.state()
            self.assertIn("<img src=", d.clipboard())
            self.assertNotIn("<", state["safe"])
            self.assertNotIn("tracker", d.log.read_text())

    def test_real_host(self):
        with display("host", "1140x760") as d:
            def focused():
                screens = json.loads(d.run("swaymsg", "-rt", "get_workspaces"))
                return next(ws["name"] for ws in screens if ws["focused"])
            d.run("swaymsg", "workspace 2")
            d.wait(lambda: focused() == "2")
            d.ipc("shell", "summon", PLUGIN, '{"action":"start"}')
            d.wait(lambda: focused() == "1")
            self.assertEqual(1, d.calls().count({"args": ["engine"]}))
            d.pointer(1118, 14, "press button3", "release button3")
            d.wait(lambda: {"command": {"cmd": "stop"}} in d.calls())
            d.wait(lambda: d.calls().count({"ready": True}) == 1)
            time.sleep(.15)
            d.pointer(1118, 14, "press button3", "release button3")
            d.wait(lambda: d.calls().count({"ready": True}) == 2)
            d.ipc("shell", "hide", PLUGIN)
            d.wait(lambda: d.calls().count({"command": {"cmd": "stop"}}) == 2)
            d.pointer(1118, 14, "press button1", "release button1")
            d.wait(lambda: '"Parley"' in d.run("swaymsg", "-rt", "get_tree"))
            self.assertEqual(2, d.calls().count({"args": ["engine"]}))
