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
        catalogs = {p.stem: json.loads(p.read_text()) for p in (ROOT / "i18n").glob("*.json")}
        english = catalogs.pop("en")
        for locale, texts in catalogs.items():
            with self.subTest(locale=locale):
                self.assertEqual(english.keys(), texts.keys())
                for key, value in english.items():
                    self.assertTrue(texts[key].strip(), key)
                    self.assertCountEqual(re.findall(r"%\d+", value), re.findall(r"%\d+", texts[key]), key)
        for code in ("no-key bad-key no-credit rate-limited network no-audio-device engine-refused translation-refused "
                     "translation-access not-set-up unsupported-language already-running internal audio-not-saved transcript-not-saved").split():
            self.assertIn("error." + code, english)
        self.assertIn("overloaded", english)
        for path in [*ROOT.glob("*.qml"), *(ROOT / "ui").glob("*.qml")]:
            for key in re.findall(r'\.t\("([^"]+)"[),]', path.read_text()):
                self.assertIn(key, english, path)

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
    def test_middle_click_opens_settings_before_any_call(self):
        with display("host-idle", "1140x760") as d:
            self.assertEqual(d.calls(), [])
            d.pointer(1118, 14, "press button2", "release button2")
            d.wait(lambda: {"args": ["engines"]} in d.calls())
            config = d.work / "home/.config/omarchy/shell.json"
            d.toggle_bar_icon()
            d.wait(lambda: json.loads(config.read_text())["bar"]["layout"]["right"][0].get("showIcon") is False)
            self.assertEqual(d.calls(), [{"args": ["settings", "get"]}, {"args": ["engines"]}])

    def test_settings_in_the_bar_and_when_hidden(self):
        with display("host", "1140x760") as d:
            config = d.work / "home/.config/omarchy/shell.json"
            def shown():
                return json.loads(config.read_text())["bar"]["layout"]["right"][0].get("showIcon", True)
            d.pointer(1118, 14, "press button2", "release button2")
            d.toggle_bar_icon()
            d.wait(lambda: not shown())
            self.assertNotIn({"command": {"cmd": "stop"}}, d.calls())
            d.keys("w", ctrl=True)
            d.wait(lambda: '"Parley"' not in d.run("swaymsg", "-rt", "get_tree"))
            d.pointer(1118, 14, "press button1", "release button1")
            self.assertNotIn('"Parley"', d.run("swaymsg", "-rt", "get_tree"))
            d.ipc("shell", "summon", PLUGIN, '{"action":"settings"}')
            d.toggle_bar_icon("space", visit=2)
            d.wait(shown)
            self.assertEqual(1, d.calls().count({"args": ["engine"]}))

    def test_bar_only_while_active(self):
        with display("host-idle", "1140x760") as d:
            def visible():
                slots = json.loads(d.ipc("shell", "debugBarGeometry"))
                return next(slot["visible"] for slot in slots if slot["id"] == PLUGIN)

            d.pointer(1118, 14, "press button2", "release button2")
            d.wait(lambda: "Parley Settings opened" in d.log.read_text())
            d.keys("Tab", "Tab", "Tab", "Tab", "space")
            d.wait(lambda: not visible())
            config = d.work / "home/.config/omarchy/shell.json"
            d.wait(lambda: json.loads(config.read_text())["bar"]["layout"]["right"][0].get("onlyWhileActive"))
            d.keys("w", ctrl=True)
            d.wait(lambda: '"Parley"' not in d.run("swaymsg", "-rt", "get_tree"))
            self.assertEqual(d.ipc("shell", "summon", PLUGIN, "{}"), "ok")
            d.wait(lambda: '"Parley"' in d.run("swaymsg", "-rt", "get_tree"))
            self.assertFalse(visible())
            self.assertNotIn({"args": ["engine"]}, d.calls())
            d.keys("space", ctrl=True)
            d.wait(lambda: {"ready": True} in d.calls() and visible())
            d.pointer(1118, 14, "press button3", "release button3")
            d.wait(lambda: {"command": {"cmd": "stop"}} in d.calls() and not visible())

    def test_settings_active_icon_keeps_its_preference(self):
        with display("empty", "2304x1536", scale=2, font_size=16, theme="gruvbox") as d:
            d.probe("settings")
            # The extra line in Japanese used to make the scrollbar resize the form in a loop.
            language = d.work / "home/.config/omarchy/language"
            language.write_text("ja")
            d.click("使用中のみ表示")
            d.until(lambda s: not s["icon"])
            language.write_text("en")
            d.click("Copy command to open Parley")
            self.assertEqual(d.clipboard(), f"omarchy-shell shell summon {PLUGIN} '{{}}'")
            hold = d.work / "hold"
            for enabled in (False, True):
                d.click("Show bar icon")
                expected = [True] if enabled else []
                d.wait(lambda: [b["checked"] for b in d.tools() if b["name"] == "Only while active"] == expected)
                self.assertFalse(d.state()["icon"])
                d.click("Test audio")
                hold.touch()
                d.click("Test mic")
                self.assertEqual(d.until(lambda s: s["testing"])["icon"], enabled)
                hold.unlink()
                self.assertFalse(d.until(lambda s: not s["testing"])["icon"])
                d.keys("Escape")
                d.probe("settings")
            d.click("Only while active")
            d.until(lambda s: s["icon"])

    def test_settings_theme_and_caption_preferences(self):
        with display("empty", "420x260") as d:
            self.assertEqual("#7aa2f7", d.state()["color"])
            d.keys("comma", ctrl=True)
            d.click("Use status colors")
            d.until(lambda s: s["color"] == "#a9b1d6")
            d.click("Show bar icon")
            d.until(lambda s: not s["icon"])
            d.click("Copy restore command")
            self.assertEqual(d.clipboard(), f"omarchy bar set {PLUGIN} showIcon true --json")
            d.click("Show bar icon")
            d.until(lambda s: s["icon"])
            d.click("Use status colors")
            d.click("Larger text")
            d.keys("Tab", "Return", "Down", "Return")
            d.until(lambda s: not s["saving"] and s["settings"]["layout"] == "rows")
            self.assertEqual(17, json.loads((d.work / "prefs").read_text())["textSize"])
            d.keys("Return")  # reopen the nested layout picker
            d.wait(lambda: "Fit to window" in d.probe("labels"))
            d.keys("comma", ctrl=True)
            d.wait(lambda: "Fit to window" not in d.probe("labels"))
            d.keys("comma", ctrl=True)
            d.keys("space", ctrl=True)
            d.until(lambda s: s["phase"] == "listening" and s["color"] == "#9ece6a")
            self.assertEqual("#f7768e", d.event("recording", on=True)["color"])
            d.keys("comma", ctrl=True)
            d.wait(lambda: any(b["name"] == "Show bar icon" for b in d.tools()))
            d.keys("Right")
            d.wait(lambda: any(b["name"] == "Test mic" and not b["enabled"] for b in d.tools()))
            self.assertIn("Ctrl+Space to stop captions", " ".join(d.probe("labels")))
            d.keys("space", ctrl=True)
            d.until(lambda s: not s["busy"])

    def test_settings_clear_bar_and_removal(self):
        with display("empty") as d:
            # Tokyo Night with the host's dark ink for a light wallpaper.
            self.assertNotEqual("#7aa2f7", d.probe("clearBar")["color"])
            d.probe("settings")
            d.probe("removeBar")
            self.assertIn("Add Parley to the bar in Omarchy to show its icon.", d.probe("labels"))
            self.assertFalse(next(b["enabled"] for b in d.tools() if b["name"] == "Show bar icon"))

    def test_settings_accessible_toggle_changes_the_actual_choice(self):
        with display("empty") as d:
            d.probe("settings")
            d.keys("Tab", "Tab", "Tab")
            d.probe("toggle")
            d.until(lambda s: not s["icon"])
            d.click("Test audio")
            d.keys("Tab", "Tab", "Tab", "Tab", "space")
            self.assertTrue(any(b["name"] == "Play my voice back once" and b["checked"] for b in d.tools()))
            d.probe("toggle")
            d.click("Test mic")
            d.wait(lambda: "Sound detected." in d.probe("labels"))
            self.assertEqual(["test-audio", "mic"], d.calls()[-1]["args"])

    def test_settings_bar_keeps_recording_and_call_state(self):
        with display("empty") as d:
            d.probe("settings")
            d.click("Only while active")
            d.keys("Escape")
            self.assertFalse(d.state()["icon"])
            d.probe("again")
            d.until(lambda s: s["phase"] == "listening")
            dot = d.event("recording", on=True)["glyph"]
            states = [d.event("state", state=phase) for phase in ("paused", "reconnecting")]
            states.append(d.event("error", code="network", fatal=True))
            self.assertEqual(3, len({s["glyph"] for s in states}))
            for s in states:
                self.assertTrue(s["icon"])
                self.assertIn("Saving audio", s["barTip"])
                self.assertIn(dot, s["glyph"])
                self.assertNotEqual(dot, s["glyph"])

    def test_audio_checks_without_setup(self):
        with display("first", "420x260", theme="catppuccin-latte", language="es") as d:
            d.click("Ajustes")
            d.click("Probar audio")
            self.assertFalse(any("test-audio" in row.get("args", []) for row in d.calls()))
            d.click("Probar micrófono")
            d.until(lambda s: s["testing"] and s["level"] > 0)
            d.until(lambda s: not s["testing"])
            self.assertIn("Se detectó sonido.", d.probe("labels"))
            d.click("Reproducir mi voz una vez")
            d.click("Probar micrófono")
            d.until(lambda s: not s["testing"])
            self.assertIn("¿Oíste tu voz?", " ".join(d.probe("labels")))
            d.click("Probar micrófono")
            d.until(lambda s: not s["testing"])
            self.assertEqual([row["args"][1:] for row in d.calls() if "test-audio" in row.get("args", [])],
                             [["mic"], ["mic", "--playback"], ["mic"]])
            d.click("Reproducir tono")
            d.until(lambda s: not s["testing"])
            self.assertIn("¿Oíste el tono?", " ".join(d.probe("labels")))
            (d.work / "silent").touch()
            d.click("Probar sonido")
            d.until(lambda s: not s["testing"])
            self.assertIn("Sin sonido", " ".join(d.probe("labels")))
            self.assertFalse(d.state()["settings"]["mic"] or (d.work / "prefs").exists())
            self.assertEqual({row["args"][0] for row in d.calls()}, {"settings", "engines", "test-audio"})

    def test_audio_check_paging_with_large_text(self):
        with display("recording", "420x260", language="es", font_size=22) as d:
            def tone():
                return next(b for b in d.tools() if b["name"] == "Reproducir tono")
            self.assertTrue(all(0 < b["x"] < d.width for b in d.tools()))
            d.keys("comma", ctrl=True)
            d.keys("Right")
            self.assertFalse(tone()["enabled"])
            start = tone()["y"]
            # The compositor can acknowledge a key before Qt scrolls the form.
            for prefix in ("", "KP_"):
                d.keys(prefix + "Page_Down")
                d.wait(lambda: tone()["y"] < start)
                d.keys(prefix + "Page_Up")
                d.wait(lambda: round(tone()["y"] - start, 7) == 0)
            d.keys("space", ctrl=True)
            d.until(lambda s: not s["busy"])
            d.keys("Tab", "Tab", "Tab", "Tab", "Tab", "Return")
            d.wait(lambda: "¿Oíste el tono?" in " ".join(d.probe("labels")))
            end = tone()["y"]
            d.keys("Page_Up")
            d.wait(lambda: tone()["y"] > end)
            d.keys("Page_Down")
            d.wait(lambda: round(tone()["y"] - end, 7) == 0)
            self.assertTrue(tone()["focused"])
            self.assertEqual(d.calls().count({"args": ["test-audio", "speakers"]}), 1)

    def test_compact_privacy_and_layout_labels(self):
        def readable(*labels):
            # The text changes before Qt has sized the newly visible rows.
            d.wait(lambda: set(labels) <= set(d.probe("labels")) - set(d.probe("truncated")))

        with display("live", "420x260", font_size=12) as d:
            d.keys("i", ctrl=True)
            d.until(lambda s: s["settings"]["insights"])
            d.wait(lambda: d.probe("labels").count("EN") == 2)  # toolbar and pane
            d.event("config", id="2026-06-24_090000", engine="google-live", mode="translate",
                    source="es-ES", target="pt-BR", mic=False)
            readable("Original", "Translation", "PT-BR")
            self.assertEqual(d.state()["panes"][1]["language"], "Brazilian Portuguese")
        with display("empty", "840x520", scale=2, font_size=18) as d:
            readable("Press Ctrl+Space to start.", "Translations appear here.")
        with display("empty", "420x260", language="de", font_size=22) as d:
            readable("OpenAI Live", "Übersetzen", "Ctrl+Space", "Englisch")
            d.click("mode")
            d.keys("Down", "Return")
            d.until(lambda s: s["settings"]["mode"] == "transcribe")
            readable("Mitschreiben")
        with display("empty", "420x620", language="es") as d:
            d.keys("comma", ctrl=True)
            d.click("Configurar")
            readable("Parley", "OpenAI Live", "Traducir")
            d.click("Ver subtítulos")
            d.until(lambda s: not s["setup"])
        with display("recording", "420x260", language="es", font_size=22) as d:
            notice = "El audio se envía a OpenAI"
            readable(notice, "Original", "Traducción")
            d.click("Ocultar Original")
            d.until(lambda s: len(s["panes"]) == 1)
            readable(notice)
            d.keys("space", ctrl=True)
            d.until(lambda s: not s["busy"])
            d.keys("comma", ctrl=True)
            readable("Ajustar a la ventana")

    def test_compact_engine_menu_shows_the_selection_and_full_prices(self):
        with display("live", "420x260", language="es", font_size=22) as d:
            # Google and Local are the final two engines in the test list.
            d.event("config", id="2026-06-24_090000", engine="google-live", mode="translate",
                    source="es-ES", target="en", mic=False)
            d.click("engine")
            d.until(lambda s: s.get("viewEnd"))
            d.wait(lambda: "Local · Whisper Small" in d.probe("labels") and not d.probe("truncated"))
            self.assertEqual(sum("USD/h" in label for label in d.probe("labels")), 3)
            d.keys("Up", "Return")
            d.until(lambda s: s["settings"]["engine"] == "openai-phrases")

    def test_compact_captions_with_notices(self):
        def check_room(d):
            d.until(lambda s: len(s["panes"]) == 2 and all(
                p["y"] + p["height"] - p["top"] >= 24 for p in s["panes"]))

        with display("live", "420x260", language="es", font_size=22) as d:
            d.keys("i", ctrl=True)
            d.click("Conectar un agente")
            d.until(lambda s: s["notice"] == "promptCopied" and s["settings"]["insights"])
            check_room(d)
        with display("live", "420x260", language="es", font_size=16) as d:
            d.event("error", code="missed", fatal=False)
            d.event("error", code="translation-refused", fatal=True)
            d.event("session.ended", reason="error", saved=True, complete=False)
            d.wait(lambda: "Falló la traducción" in " ".join(d.probe("labels")))
            check_room(d)
            d.click("Cerrar aviso")
            d.wait(lambda: "Pueden faltar palabras" in " ".join(d.probe("labels")))

    def test_settings_github_links(self):
        with display("empty") as d:
            d.keys("comma", ctrl=True)
            base = "https://github.com/dataforxyz/omarchy-parley"
            expected = {"GitHub": base, "View issues": base + "/issues", "Report an issue": base + "/issues/new"}
            d.wait(lambda: "Report an issue" in d.probe("labels"))
            self.assertEqual({b["label"]: b["description"] for b in d.tools() if b["label"] in expected}, expected)
            self.assertIn("issues are public", " ".join(d.probe("labels")))
            self.assertFalse(d.state()["busy"])

    def test_audio_check_cancellation(self):
        with display("empty") as d:
            (d.work / "hold").touch()
            for key, ctrl in [("space", True), ("Escape", False), ("w", True)]:
                d.probe("settings")
                d.click("Test audio")
                d.click("Test mic")
                d.until(lambda s: s["testing"] and s["level"] > 0)
                d.probe("again")
                self.assertIn("Stop the test before starting captions.", d.probe("labels"))
                self.assertIn("Microphone on", d.state()["barTip"])
                self.assertFalse(any(b["enabled"] for b in d.tools() if b["name"] == "Play tone"))
                d.keys(key, ctrl=ctrl)
                d.until(lambda s: not s["testing"])
            self.assertFalse(d.state()["loaded"])
            self.assertNotIn({"args": ["engine"]}, d.calls())

    def test_audio_check_errors_and_leaving_the_tab(self):
        with display("empty") as d:
            d.click("engine")
            d.probe("settings")
            self.assertIn("Test audio", [b["name"] for b in d.tools()])
            d.click("Test audio")
            for code, hint in (("busy", "other test or call"), ("monitor", "Choose a microphone"),
                               ("playback-failed", "Check your output"), ("unexpected", "Device unavailable")):
                (d.work / "fail").write_text(code)
                d.click("Play my voice back once")
                d.click("Test mic")
                d.until(lambda s: not s["testing"])
                message = next(b["description"] for b in d.tools() if b["name"] == "Test mic")
                self.assertIn(hint, message)
                self.assertNotIn("Ctrl+Space", message)
            (d.work / "hold").touch()
            d.click("Test mic")
            d.until(lambda s: s["testing"] and s["level"] > 0)
            d.keys("Tab")  # disabled controls are skipped
            d.keys("Left")
            d.until(lambda s: not s["testing"])
            self.assertNotIn("Test mic", [b["name"] for b in d.tools()])
            self.assertEqual([row["args"][1:] for row in d.calls() if "test-audio" in row.get("args", [])],
                             [["mic", "--playback"]] * 4 + [["mic"]])

    def test_help_end_reaches_the_last_line(self):
        with display("live", "420x260", language="es", font_size=16) as d:
            d.keys("F1")
            d.wait(lambda: any(b["name"] == "Cerrar ayuda" for b in d.tools()))
            d.keys("End")
            d.until(lambda s: s.get("viewEnd"))
            self.assertNotRegex(d.log.read_text(), r"negative cache|Binding loop")

    def test_help_and_escape(self):
        with display("first", "420x260", theme="catppuccin-latte", language="es") as d:
            d.keys("m", ctrl=True)
            d.until(lambda s: s["settings"]["mic"])
            d.click("Ayuda · F1")
            self.assertIn("platform.openai.com/api-keys", " ".join(d.probe("labels")))
            d.keys("Right")
            d.wait(lambda: "Ctrl+Space" in d.probe("labels"))
            # Arrow keys from the tabs keep focus there. From the list they
            # leave the reader ready to scroll with Home and End.
            d.keys("Tab", "Left", "Right")
            d.wait(lambda: any(b["name"] == "Atajos" and b["focused"] for b in d.tools()))
            d.keys("Tab")
            d.wait(lambda: any(b["name"] == "Cerrar ayuda" and b["focused"] for b in d.tools()))
            d.keys("Escape")
            self.assertTrue(d.state()["setup"])
            self.assertNotIn({"args": ["engine"]}, d.calls())
        with display() as d:
            d.keys("F1")
            d.wait(lambda: any(b["name"] == "Close help" for b in d.tools()))
            d.keys("F1")
            d.wait(lambda: all(b["name"] != "Close help" for b in d.tools()))
            d.keys("Escape")
            self.assertTrue(d.state()["loaded"])
            self.assertEqual(d.state()["phase"], "listening")
            d.click("Connect an agent")
            d.until(lambda s: s["notice"] == "promptCopied")
            self.assertTrue(any(b["name"] == "Connect an agent" and b["focused"] for b in d.tools()))
            self.assertIn("Audio goes to OpenAI", d.probe("labels"))

    def test_display_language_follows_omarchy_without_changing_the_call(self):
        with display("live", language="pt") as d:
            language = d.work / "home/.config/omarchy/language"
            before = d.state()["settings"]
            for code in "pt pt-BR es-MX fr de it zh-CN ja ko hi ar da".split():
                with self.subTest(language=code):
                    locale = {"es-MX": "es", "da": "en"}.get(code, code)
                    texts = json.loads((ROOT / "i18n" / f"{locale}.json").read_text())
                    language.write_text(code)
                    d.wait(lambda: any(b["name"] == texts["settings"] for b in d.tools()))
                    state = d.until(lambda s: s["panes"][-1]["language"] == texts["lang.en"])
                    self.assertEqual(state["settings"], before)
                    self.assertEqual(state["phase"], "listening")

    def test_mirrored_settings_and_help(self):
        with display("empty", "420x260", language="ar") as d:
            def switch_left(first, second, close):
                def mirrored():
                    x = {b["name"]: b["x"] for b in d.tools()}
                    return x.keys() >= {first, second, close} and x[first] > x[second] > x[close]
                d.wait(mirrored)
                d.keys("Left")

            d.keys("comma", ctrl=True)
            switch_left("الإعدادات", "اختبار الصوت", "إغلاق الإعدادات")
            d.wait(lambda: any(b["name"] == "اختبار الميكروفون" for b in d.tools()))
            d.keys("F1")
            switch_left("دليل سريع", "الاختصارات", "إغلاق المساعدة")
            d.wait(lambda: "Ctrl+Space" in d.probe("labels"))

    def test_close_through_popup(self):
        for scene, popup in (("live", "Help · F1"), ("live", "engine"), ("speakers", "Identify speakers")):
            with self.subTest(popup=popup), display(scene) as d:
                d.click(popup)
                d.keys("w", ctrl=True)
                d.until(lambda s: not s["loaded"] and s["phase"] == "idle")
                if scene == "live":
                    d.wait(lambda: {"command": {"cmd": "stop"}} in d.calls())
                d.probe("open")
                d.wait(lambda: '"Parley"' in d.run("swaymsg", "-rt", "get_tree"))
                d.keys("h", ctrl=True)
                d.until(lambda s: s["page"] == "history")

    def test_regression_fresh_start(self):
        with display("empty") as d:
            d.keys("w", ctrl=True)
            d.until(lambda s: not s["loaded"])
            (d.work / "prefs").write_text(json.dumps(dict(mic=True, target="fr", textSize=21)))
            d.probe("again")
            state = d.until(lambda s: s["phase"] == "listening")
            self.assertEqual((True, "fr", 21), tuple(state["settings"][k] for k in ("mic", "target", "textSize")))
            self.assertTrue(any(b["name"] == "Stop including my microphone" and b["active"] for b in d.tools()))

    def test_regression_confirmed(self):
        with display() as d:
            state = d.event("session.started", id="2026-06-24_090000", engine="google-live",
                            mode="transcribe", mic=False, target="fr", source="es")
            self.assertFalse(state["settings"]["mic"])
            self.assertEqual("google-live", state["settings"]["engine"])
            self.assertIn("Audio goes to Google", d.probe("labels"))
            state = d.event("config", id="2026-06-24_090000", engine="openai-live",
                            mode="translate", mic=True, target="en", source="es")
            self.assertTrue(state["settings"]["mic"])
            self.assertIn("Microphone on", state["barTip"])
            state = d.event("config", id="2026-06-24_090000", engine="openai-live",
                            mode="translate", mic=False, target="en", source="es")
            self.assertNotIn("Microphone on", state["barTip"])

    def test_regression_pending(self):
        with display() as d:
            for current, action in [(True, "Turning microphone off…"), (False, "Turning microphone on…")]:
                hold = d.work / "hold"
                hold.touch()
                if current:
                    d.click("engine")
                    d.keys("Down", "Down", "Return")
                    d.wait(lambda: any(entry.get("command", {}).get("engine") == "google-live" for entry in d.calls()))
                    self.assertEqual("OpenAI Live", next(b["label"] for b in d.tools() if b["name"] == "engine"))
                    self.assertIn("Audio goes to OpenAI", d.probe("labels"))
                d.keys("m", ctrl=True)
                d.until(lambda s: s["settings"]["mic"] != current)
                d.until(lambda s: not s["saving"])
                self.assertFalse(json.loads((d.work / "prefs").read_text())["mic"])
                mic = next(b for b in d.tools() if b["name"] == action)
                self.assertEqual(current, mic["active"])
                self.assertIn(action, d.probe("labels"))
                hold.unlink()
                next_hint = "Include my microphone as a separate track" if current else "Stop including my microphone"
                d.wait(lambda: any(b["name"] == next_hint and b["active"] != current for b in d.tools()))

    def test_regression_warnings(self):
        with display() as d:
            for code in ("missed", "overloaded"):
                with self.subTest(code=code):
                    state = d.event("error", code=code, fatal=False)
                    self.assertEqual(("", "listening"), (state["problem"], state["phase"]))
                    self.assertIn("words may be missing", " ".join(d.probe("labels")))
                    self.assertIn("Audio goes to OpenAI", d.probe("labels"))
            d.event("session.ended", complete=False, saved=True, reason="stopped")
            self.assertIn("words may be missing from this call", " ".join(d.probe("labels")))

    def test_failed_start_leaves_the_previous_call_intact(self):
        with display() as d:
            d.click("Stop")
            count = d.until(lambda s: s["phase"] == "idle")["count"]
            (d.work / "busy").touch()
            d.click("Start")
            state = d.until(lambda s: not s["busy"] and s["problem"] == "already-running")
            self.assertEqual(count, state["count"])
            self.assertNotIn("words may be missing", " ".join(d.probe("labels")))

    def test_regression_device(self):
        with display() as d:
            self.assertEqual("no-audio-device", d.event("state", state="reconnecting", code="no-audio-device")["problem"])
            self.assertEqual("", d.event("state", state="listening")["problem"])

    def test_alerts_leave_room_for_captions(self):
        with display("recording", "420x260", language="es") as d:
            d.event("recording", on=False)
            d.event("error", code="audio-not-saved", fatal=False)
            d.event("state", state="reconnecting", code="network")
            d.event("error", code="missed", fatal=False)
            d.wait(lambda: "Sin conexión" in " ".join(d.probe("labels")))
            self.assertTrue(any(b["name"] == "Detener" for b in d.tools()))
            for p in d.state()["panes"]:
                self.assertGreaterEqual(p["y"] + p["height"] - p["top"], 20)
            d.event("state", state="listening")
            d.keys("space", ctrl=True)
            d.until(lambda s: not s["busy"])
            self.assertTrue(all(0 < b["x"] < 420 for b in d.tools()))

    def test_regression_order(self):
        with display("order") as d:
            for page in ("live", "archive"):
                if page == "archive":
                    d.keys("h", ctrl=True)
                    d.until(lambda s: s["history"] > 0)
                    d.keys("Return")
                    d.until(lambda s: s["page"] == "archive")
                with self.subTest(page=page):
                    source, target = d.state()["panes"]
                    self.assertTrue(source["words"].startswith("¿Cómo vamos"))
                    self.assertTrue(target["words"].startswith("How are"))
                    d.click("Copy entire pane")
                    text = d.clipboard()
                    self.assertLess(text.index("Ya terminamos"), text.index("¿Podemos"))

    def test_regression_anchor(self):
        with display("scroll") as d:
            before = d.state()["panes"][0]
            self.assertGreater(before["index"], 0)
            part = dict(seg=1000, side="source", track="them", text="A question")
            d.event("partial", **part)
            d.event("segment", **part, start=1, end=2)
            time.sleep(.18)
            after = d.state()["panes"][0]
            self.assertEqual(before["index"]+1, after["index"])
            self.assertEqual((before["words"], before["offset"]), (after["words"], after["offset"]))
            d.click("Copy entire pane")
            self.assertEqual(1, d.clipboard().count("A question"))
            self.assertIn("A question", d.clipboard().split("\n")[0])

    def test_regression_auto(self):
        with display("auto") as d:
            def source():
                return next(b for b in d.tools() if b["name"] == "source")
            self.assertFalse(source()["enabled"])
            self.assertEqual("Auto", source()["label"])
            self.assertEqual("Auto", d.state()["panes"][0]["language"])
            d.click("mode")
            d.keys("Down", "Return")
            d.until(lambda s: s["settings"]["mode"] == "transcribe")
            self.assertEqual("Spanish", source()["label"])
            self.assertTrue(source()["enabled"])

    def test_regression_duration_and_search(self):
        with display("history") as d:
            self.assertIn("Transcripts on this computer", d.probe("labels"))
            self.assertNotIn("Audio goes to OpenAI", d.probe("labels"))
            with self.subTest("duration"):
                self.assertIn("10:25", d.probe("labels"))
            d.keys(text="plaza")
            d.until(lambda s: s["history"] == 1)
            self.assertIn({"args": ["sessions", "search", "-"]}, d.calls())
            self.assertNotIn("plaza", str(d.calls()))

    def test_regression_insight(self):
        with display("archive") as d:
            self.assertIn("Bring a camera to compare the signs.", d.probe("labels"))
            d.click("Copy insight")
            self.assertEqual("Bring a camera to compare the signs.", d.clipboard())

    def test_regression_full_copy(self):
        with display("history") as d:
            (d.work / "large").touch()
            d.keys("Return")
            d.until(lambda s: s["page"] == "archive")
            d.click("Copy entire pane")
            d.until(lambda s: s["notice"] == "copied")
            text = d.clipboard().split("\n\n")
            self.assertEqual(32002, len(text))
            self.assertIn("Line 0", text[0])
            self.assertIn("Line 32001", text[-1])
            self.assertIn("Recent text only", d.probe("labels"))

    def test_audio_choice_and_indicator(self):
        with display("empty") as d:
            self.assertFalse(d.state()["settings"]["saveAudio"])
            d.click("Settings")
            d.click("Setup")
            consent = d.wait(lambda: next((b["description"] for b in d.tools() if b["name"] == "Save audio"), None))
            self.assertIn("consent", consent)
            self.assertIn(consent, d.probe("labels"))
            d.click("Include my microphone as a separate track")
            self.assertIn("About $4.08 USD/hour with mic", " ".join(d.probe("labels")))
            d.click("Stop including my microphone")
            d.click("Save audio")
            d.click("Start listening")
            d.until(lambda s: s["phase"] == "listening" and s["recording"])
            self.assertIn("Saving audio", " ".join(d.probe("labels")))
            d.click("Copy entire pane")
            self.assertIn("Saving audio", " ".join(d.probe("labels")))
            d.keys("h", ctrl=True)
            d.until(lambda s: s["page"] == "history")
            self.assertIn("Saving audio", " ".join(d.probe("labels")))
            d.click("Stop")
            d.until(lambda s: s["phase"] == "idle" and not s["recording"])
            self.assertNotIn("Saving audio", " ".join(d.probe("labels")))
            self.assertFalse(any("saveAudio" in row.get("command", {}) for row in d.calls()))
            self.assertTrue(json.loads((d.work / "prefs").read_text())["saveAudio"])

    def test_storage_recording_events(self):
        with display() as d:
            def check(on):
                state = d.state()
                self.assertEqual(on, state["recording"])
                self.assertEqual(on, "Saving audio" in state["barTip"])
                self.assertEqual(on, "Saving audio" in " ".join(d.probe("labels")))
            check(False)
            d.event("recording", on=True)
            check(True)
            d.event("state", state="paused")
            check(True)
            d.event("recording", on=False)
            d.event("recording", on="true")
            d.event("audio", track="them", file="audio-them.wav", start=time.time(), rate=16000)
            d.event("config", id="2026-06-24_090000", engine="openai-live", mode="translate",
                    source="es", target="en", mic=True, saveAudio=True)
            check(False)
        with display("archive") as d:
            self.assertFalse(any(b["name"] == "Identify speakers" for b in d.tools()))

    def test_storage_before_speech(self):
        with display("empty") as d:
            prefs = d.work / "prefs"
            prefs.write_text(json.dumps({"saveAudio": True}))
            hold = d.work / "hold-start"
            hold.touch()
            (d.work / "hold-words").touch()
            d.click("Start")
            d.wait(lambda: {"args": ["engine"]} in d.calls())
            with self.subTest("no optimistic sign while waiting"):
                self.assertFalse(d.state()["recording"])
                self.assertIn("Getting ready… Please wait.", d.probe("labels"))
            prefs.write_text(json.dumps({"saveAudio": False}))
            hold.unlink()
            state = d.until(lambda s: s["phase"] == "listening")
            self.assertIn("You can start your call or play a video now.", d.probe("labels"))
            self.assertFalse(state["recording"])
            self.assertFalse(state["settings"]["saveAudio"])
            self.assertEqual(0, state["count"])
            d.event("session.started", id="2026-06-24_090000", engine="openai-live", mode="translate",
                    source="es", target="en", mic=True, saveAudio=True)
            with self.subTest("the setting alone is not a recording"):
                self.assertNotIn("Saving audio", d.state()["barTip"])
            d.event("recording", on=True)
            self.assertIn("Saving audio", d.state()["barTip"])
            self.assertIn("Saving audio", " ".join(d.probe("labels")))
            (d.work / "hold-words").unlink()

    def test_change_from_elsewhere_lasts_one_call(self):
        with display("empty") as d:
            d.click("Start")
            d.until(lambda s: s["phase"] == "listening")
            before = d.state()["settings"]
            ident = "2026-06-24_090000"
            state = d.event("config", id=ident, engine="google-live", mode="translate", source="es",
                            target="fr", mic=True, saveAudio=False)
            self.assertEqual((state["settings"]["engine"], state["settings"]["mic"]), ("google-live", True))
            d.click("Stop")
            state = d.until(lambda s: s["phase"] == "idle")
            self.assertEqual(state["settings"], before)
            self.assertFalse([c for c in d.calls() if c.get("args", [""])[:2] == ["settings", "set"]])

    def test_mute_survives_an_obsolete_unmute_reply(self):
        with display("empty") as d:
            d.click("Start")
            d.until(lambda s: s["phase"] == "listening")
            (d.work / "hold").touch()
            d.keys("m", "m", ctrl=True)
            reply = dict(id="2026-06-24_090000", engine="openai-live", mode="translate", source="es", target="en")
            for request, mic in [(1, True), (2, False)]:
                state = d.event("config", request=request, mic=mic, **reply)
                self.assertFalse(state["settings"]["mic"])
            d.until(lambda s: not s["saving"])
            self.assertFalse(json.loads((d.work / "prefs").read_text())["mic"])
            self.assertNotIn("mic=true", str(d.calls()))
            (d.work / "hold").unlink()

    def test_refusal_restores_the_saved_choice_not_a_temporary_one(self):
        with display("empty") as d:
            (d.work / "installed").touch()
            (d.work / "only-fr").touch()  # the requested engine requires the temporary target
            prefs = d.work / "prefs"
            prefs.write_text(json.dumps({"engine": "local"}))
            d.click("Start")
            d.until(lambda s: s["phase"] == "listening" and s["settings"]["engine"] == "local")
            d.event("config", id="2026-06-24_090000", engine="openai-live", mode="translate",
                    source="es", target="fr", mic=False, saveAudio=False)
            (d.work / "refuse").write_text(json.dumps({"engine": "openai-live", "target": "fr"}))
            d.click("engine")
            d.keys("Down", "Down", "Return")
            d.until(lambda s: s["problem"] == "no-key" and s["settings"]["engine"] == "openai-live")
            d.click("Stop")
            state = d.until(lambda s: s["settings"]["engine"] == "local" and not s["saving"])
            self.assertEqual(state["settings"]["target"], "en")
            self.assertEqual(json.loads(prefs.read_text())["engine"], "local")
            self.assertFalse(any(c.get("args", [])[:2] == ["settings", "set"] for c in d.calls()))

    def test_old_refusal_leaves_a_newer_choice_alone(self):
        ident = "2026-06-24_090000"
        with display("empty") as d:
            (d.work / "installed").touch()
            d.click("Start")
            d.until(lambda s: s["phase"] == "listening")
            (d.work / "hold").touch()  # answer by hand
            for engine, keys in (("google-live", ("Down", "Down")), ("local", ("Down",))):
                d.click("engine")
                d.keys(*keys, "Return")
                d.until(lambda s: s["settings"]["engine"] == engine)
            asked = [c["command"] for c in d.calls() if c.get("command", {}).get("engine")]
            d.event("error", code="no-key", fatal=False)
            reply = dict(id=ident, mode="translate", source="es", target="en", mic=False)
            state = d.event("config", engine="openai-live", request=1, **reply)
            self.assertEqual(state["settings"]["engine"], "local", asked)
            state = d.event("config", engine="local", request=2, **reply)
            self.assertEqual(state["settings"]["engine"], "local")
            d.until(lambda s: not s["saving"])
            self.assertEqual(json.loads((d.work / "prefs").read_text())["engine"], "local")
            (d.work / "hold").unlink()

    def test_stop_shortcut_beats_whatever_has_focus(self):
        with display("empty") as d:
            for name, *then in (("Include my microphone as a separate track",), ("engine", "Escape"),
                                ("engine", "Down", "Down"), ("target", "Down"), (None, "F1")):
                with self.subTest(name=name, then=then):
                    d.click("Start")
                    d.until(lambda s: s["phase"] == "listening")
                    if name:
                        d.click(name)
                    if then:
                        d.keys(*then)
                    time.sleep(.2)
                    before = d.state()["settings"]
                    d.keys("space", ctrl=True)
                    self.assertEqual(d.until(lambda s: s["phase"] == "idle")["settings"], before)
                    # A preferences write may finish after the engine stopped.
                    commands = [row["command"]["cmd"] for row in d.calls() if "command" in row]
                    self.assertEqual(commands[-1], "stop")

    def test_refusal_goes_back_to_the_last_accepted_choice(self):
        with display("empty") as d:
            (d.work / "installed").touch()
            prefs = d.work / "prefs"
            prefs.write_text(json.dumps({"engine": "openai-live", "mic": True}))
            d.click("Start")
            d.until(lambda s: s["phase"] == "listening")
            (d.work / "hold").touch()  # answer by hand
            for engine, keys in (("local", ["Down"] * 3), ("google-live", ["Up"])):
                d.click("engine")
                d.keys(*keys, "Return")
                self.assertFalse(d.until(lambda s: s["settings"]["engine"] == engine)["saving"])
            self.assertEqual(json.loads(prefs.read_text())["engine"], "openai-live")
            reply = dict(id="2026-06-24_090000", engine="local", mode="translate", source="es",
                         target="en", mic=True)
            d.event("config", request=1, **reply)
            d.event("error", code="no-key", fatal=False)
            state = d.event("config", request=2, **reply)
            self.assertEqual(state["settings"]["engine"], "local")
            d.until(lambda s: not s["saving"])
            self.assertEqual(json.loads(prefs.read_text())["engine"], "local")
            self.assertNotIn("engine=google-live", str(d.calls()))
            (d.work / "hold").unlink()

    def test_engine_change_keeps_saved_languages_it_supports(self):
        with display("empty") as d:
            prefs = d.work / "prefs"
            prefs.write_text(json.dumps({"engine": "openai-phrases", "source": "es", "target": "fr"}))
            d.click("Start")
            d.until(lambda s: s["phase"] == "listening" and s["settings"]["target"] == "fr")
            d.event("config", id="2026-06-24_090000", engine="google-live", mode="translate",
                    source="es-ES", target="pt-BR", mic=False)
            d.click("engine")
            d.keys("Up", "Up", "Return")
            d.until(lambda s: s["settings"]["engine"] == "openai-live")
            d.wait(lambda: json.loads(prefs.read_text())["engine"] == "openai-live")
            saved = json.loads(prefs.read_text())
            self.assertEqual((saved["source"], saved["target"]), ("es", "fr"))
            self.assertEqual(d.state()["settings"]["target"], "fr")

    def test_setup_repairs_damaged_settings(self):
        with display("empty") as d:
            (d.work / "damaged").touch()
            d.keys("equal", ctrl=True)
            d.until(lambda s: s["problem"] == "save" and s["setup"])
            d.click("Start listening")
            d.until(lambda s: s["phase"] == "listening")
            self.assertFalse((d.work / "damaged").exists())
            sets = [c["args"] for c in d.calls() if c.get("args", [""])[:2] == ["settings", "set"]]
            self.assertIn("engine=openai-live", sets[-1])
            self.assertIn("textSize=17", sets[-1])

    def test_history_marks_a_call_cut_short(self):
        for ended in (True, False, "live"):
            with self.subTest(ended=ended), display("history") as d:
                if ended is not True:
                    (d.work / "cut").touch()
                if ended == "live":  # another process is still recording it
                    (d.work / "live").touch()
                    d.click("Back to captions")
                    d.keys("h", ctrl=True)
                    d.wait(lambda: sum(c.get("args") == ["sessions", "list"] for c in d.calls()) > 1)
                    d.until(lambda s: not s["fetching"])
                d.keys("Return")
                d.until(lambda s: s["page"] == "archive")
                if ended is False:
                    d.click("Copy entire pane")
                    d.until(lambda s: s["notice"] == "copied")
                    d.until(lambda s: not s["notice"])
                self.assertEqual("words may be missing from this call" in " ".join(d.probe("labels")), ended is False)

    def test_storage_failures(self):
        with display("recording", "420x260") as d:
            d.event("recording", on=False)
            for code, words in [("audio-not-saved", "Audio"), ("transcript-not-saved", "transcript")]:
                with self.subTest(code=code):
                    d.event("error", code=code, fatal=False)
                    d.event("state", state="reconnecting", code="network")
                    d.event("state", state="listening")
                    state = d.event("usage", duration=750, seconds=1400, cost=1.1)
                    self.assertEqual("listening", state["phase"])
                    self.assertFalse(state["notice"])
                    labels = " ".join(d.probe("labels"))
                    self.assertIn(words.lower(), labels.lower())
                    self.assertIn("not being saved", labels)
                    self.assertNotIn("Saving audio", labels)
                    d.click("Dismiss")
                    self.assertNotIn("not being saved", " ".join(d.probe("labels")))

    def test_storage_combined(self):
        with display("recording") as d:
            d.event("recording", on=False)
            d.event("error", code="audio-not-saved", fatal=False)
            d.event("error", code="transcript-not-saved", fatal=False)
            d.event("session.ended", saved=False, complete=False, reason="stopped")
            self.assertIn("audio and transcript", " ".join(d.probe("labels")).lower())
            self.assertNotIn("Saving audio", " ".join(d.probe("labels")))

    def test_storage_unsaved_archive(self):
        with display("history") as d:
            (d.work / "unsaved").touch()
            d.keys("Return")
            d.until(lambda s: s["page"] == "archive")
            labels = " ".join(d.probe("labels"))
            self.assertNotIn("Audio saved", labels)
            self.assertIn("incomplete", labels.lower())

    def test_storage_oversize(self):
        with display("history") as d:
            (d.work / "oversize").touch()
            d.keys("Return")
            d.wait(lambda: any(row.get("args", [])[:2] == ["sessions", "show"] for row in d.calls()))
            d.until(lambda s: not s["fetching"])
            labels = " ".join(d.probe("labels"))
            self.assertIn("too large", labels)
            self.assertIn("parley/sessions/2026-06-24_090000/transcript.txt", labels)

    def test_storage_withdraw(self):
        with display("scroll") as d:
            def partial(seg, text, start=1):
                return d.event("partial", seg=seg, track="them", side="source", text=text, start=start)
            d.pointer(78, 162, "press button1")
            d.pointer(320, 247)
            d.pointer(320, 247, "release button1")
            d.keys("c", ctrl=True)
            d.until(lambda s: s["notice"] == "copied")
            original = d.clipboard()
            before = d.state()["panes"][0]
            self.assertTrue(before["selected"])
            partial(501, "Earlier")
            partial(502, "Later", 2)
            partial(501, "")
            partial(502, "Revised", 2)
            time.sleep(.12)
            after = d.state()["panes"][0]
            self.assertEqual(before["index"] + 1, after["index"])
            self.assertEqual((before["words"], before["offset"]), (after["words"], after["offset"]))
            self.assertEqual(before["first"] + 1, after["first"])
            partial(502, "")
            time.sleep(.12)
            after = d.state()["panes"][0]
            self.assertEqual(before, after)
            d.probe("clearCopy")
            d.keys("c", ctrl=True)
            d.wait(lambda: d.clipboard() == original)

    def test_storage_partial_capacity(self):
        with display() as d:
            count = d.state()["count"]
            for i in range(40):
                for text in ("Testing", ""):
                    d.event("partial", seg=100+i, track="them", side="source", text=text, start=1)
            d.event("partial", seg=900, track="them", side="source", text="", start=1)
            state = d.event("partial", seg=901, track="them", side="source", text="Still here", start=1)
            self.assertEqual(count+1, state["count"])
            self.assertEqual(2, state["pending"])
            d.click("Copy entire pane")
            self.assertTrue(d.clipboard().startswith("Them: Still here"))

    def test_storage_late_partial(self):
        with display("order") as d:
            row = dict(track="them", side="source")
            d.event("segment", **row, seg=100, start=2, end=3, text="Answer")
            d.event("partial", **row, seg=101, start=3, text="Question")
            d.event("partial", **row, seg=101, start=1, text="Question?")
            d.click("Copy entire pane")
            self.assertTrue(d.clipboard().startswith("Them: Question?\n\nThem: Answer"))
            d.event("segment", **row, seg=101, start=1, end=2, text="The question?")
            d.click("Copy entire pane")
            self.assertTrue(d.clipboard().startswith("Them: The question?\n\nThem: Answer"))

    def test_identify_speakers(self):
        with display("speakers") as d:
            d.click("Identify speakers")
            d.wait(lambda: any("49 MB" in label for label in d.probe("labels")))
            self.assertNotIn("--yes", str(d.calls()))
            d.click("Download")
            d.until(lambda s: s["downloading"])
            d.click("Cancel")
            d.until(lambda s: not s["downloading"])
            self.assertFalse((d.work / "voices").exists())
            d.click("Download")
            d.until(lambda s: s["available"])
            d.wait(lambda: any(b["name"] == "Auto" and b["focused"] for b in d.tools()))
            d.keys(text="2")
            hold = d.work / "hold"
            hold.touch()
            d.keys("Return")
            d.until(lambda s: s["identifying"] and s["fraction"] > 0)
            self.assertIn({"args": ["speakers", "2026-06-24_090000", "--count", "2"]}, d.calls())
            self.assertIn("Identifying", " ".join(d.probe("labels")))
            d.click("Cancel")
            d.until(lambda s: not s["identifying"])
            self.assertFalse(d.state()["identified"])
            hold.unlink()
            d.click("Identify speakers")
            d.click("Identify")
            d.until(lambda s: s["identified"])
            self.assertIn({"args": ["speakers", "2026-06-24_090000"]}, d.calls())
            d.click("Copy entire pane")
            self.assertIn("Speaker 1: ¿Cómo", d.clipboard())
            self.assertIn("Speaker 2: ¿Podemos", d.clipboard())
            self.assertIn("Them: Me gustaría", d.clipboard())
            self.assertIn("Me: Ya terminamos", d.clipboard())

    def test_rename_speaker(self):
        with display("named", "920x594", theme="catppuccin-latte") as d:
            d.until(lambda s: s["identified"])
            for _ in range(20):
                if any(b["focused"] and b["name"] == "Rename Speaker 1" for b in d.tools()):
                    break
                d.keys("Tab")
            else:
                self.fail("Speaker label is not keyboard accessible")
            d.keys("Return")
            d.keys(text="<Sol>")
            d.keys("Return")
            d.wait(lambda: sum(b["name"] == "Rename <Sol>" for b in d.tools()) >= 2)
            self.assertNotIn("<Sol>", str(d.calls()) + d.log.read_text())
            self.assertIn({"args": ["speakers", "2026-06-24_090000", "--name", "1"]}, d.calls())
            d.click("Copy entire pane")
            self.assertIn("<Sol>: ¿Cómo", d.clipboard())
            d.keys("Escape")
            d.until(lambda s: s["page"] == "history" and not s["fetching"])
            d.keys("Return")
            d.until(lambda s: s["page"] == "archive" and s["identified"])
            d.click("Rename <Sol>")
            d.keys("BackSpace", "Return")
            d.wait(lambda: any(b["name"] == "Rename Speaker 1" for b in d.tools()))

    def test_speaker_failure(self):
        with display("named", "420x260", language="es") as d:
            d.until(lambda s: s["identified"])
            (d.work / "fail").write_text("no-audio")
            d.click("Identificar voces")
            d.click("Identificar")
            d.until(lambda s: s["problem"] == "no-audio")
            self.assertTrue(d.state()["identified"])
            self.assertIn("No se encontró la grabación", " ".join(d.probe("labels")))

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
            d.until(lambda s: s["settings"]["split"] < state["settings"]["split"])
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

    def test_check_saved_key_without_starting_captions(self):
        with display("first", "574x740") as d:
            def labels():
                return d.probe("labels")

            self.assertNotIn("Check key", labels())
            d.click("Paste your OpenAI API key")
            d.keys(text="test-only")
            d.click("Save key")
            d.wait(lambda: any(b["name"] == "Check key" and b["focused"] for b in d.tools()))
            self.assertNotIn("check", str(d.calls()))
            hold = d.work / "hold"
            hold.touch()
            d.keys("Return")
            d.wait(lambda: "Checking with OpenAI… No audio sent." in labels())
            d.click("Save audio")
            self.assertIn("Cancel", labels())
            hold.unlink()
            d.wait(lambda: "Key accepted for live translation." in labels())
            d.click("Save audio")
            self.assertIn("Key accepted for live translation.", labels())
            self.assertIn({"args": ["key", "check", "openai-live", "translate", "auto", "en"]}, d.calls())
            d.click("mode")
            d.keys("Down", "Return")
            d.wait(lambda: "API key saved in the keyring" in labels())
            (d.work / "fail").write_text("bad-key")
            d.click("Check key")
            d.wait(lambda: "Key rejected. Replace it and try again." in labels())
            d.click("Replace key")
            d.click("Cancel")
            self.assertIn("API key saved in the keyring", labels())
            (d.work / "fail").unlink()
            d.click("Check key")
            d.wait(lambda: "Key accepted for live transcription." in labels())
            d.click("engine")
            d.keys("Down", "Return")
            d.click("Check key")
            d.wait(lambda: "Key accepted for model lookup. No phrases tested." in labels())
            self.assertIn({"args": ["key", "check", "openai-phrases", "transcribe", "auto", "en"]}, d.calls())
            self.assertFalse(d.state()["busy"])
            self.assertNotIn({"args": ["engine"]}, d.calls())
            self.assertNotIn("test-only", str(d.calls()) + d.log.read_text())

    def test_phrases_sample_requires_an_explicit_click(self):
        with display("empty", "980x620") as d:
            d.probe("settings")
            d.click("Setup")
            d.click("engine")
            d.keys("Down", "Return")
            d.wait(lambda: "Test translation" in d.probe("labels"))
            self.assertIn("charge may apply", " ".join(d.probe("labels")))
            d.click("Check key")
            d.wait(lambda: "Key accepted for model lookup. No phrases tested." in d.probe("labels"))
            self.assertNotIn("--test-translation", str(d.calls()))
            failure = d.work / "fail"
            failure.write_text("translation-access")
            d.click("Test translation")
            d.wait(lambda: any(b["name"] == "OpenAI key permissions" for b in d.tools()))
            self.assertIn("Set Chat completions to Request.", d.probe("labels"))
            failure.unlink()
            d.event("error", code="translation-access", fatal=True)
            d.click("Test translation")
            d.wait(lambda: "Test phrase translated. Audio was not tested." in d.probe("labels"))
            self.assertFalse(d.state()["problem"])
            self.assertEqual(d.state()["phase"], "idle")
            self.assertEqual(str(d.calls()).count("--test-translation"), 2)
            self.assertNotIn({"args": ["engine"]}, d.calls())
            d.event("error", code="translation-refused", fatal=True)
            d.click("mode")
            d.keys("Down", "Return")
            d.wait(lambda: "Test translation" not in d.probe("labels"))
            self.assertFalse(d.state()["problem"])
            self.assertEqual(d.state()["phase"], "idle")

    def test_cancel_key_check_when_setup_changes(self):
        with display("empty") as d:
            d.keys("comma", ctrl=True)
            d.click("Setup")
            hold = d.work / "hold"
            hold.touch()
            for action in ("Cancel", "target", "Replace key", "Back to captions"):
                d.click("Check key")
                d.wait(lambda: "Checking with OpenAI… No audio sent." in d.probe("labels"))
                d.click(action)
                if action == "target":
                    d.keys("Down", "Return")
                elif action == "Replace key":
                    d.click("Cancel")
                elif action == "Back to captions":
                    d.keys("comma", ctrl=True)
                    d.click("Setup")
                d.wait(lambda: "API key saved in the keyring" in d.probe("labels"))
            hold.unlink()
            self.assertFalse(d.state()["problem"])
            self.assertNotIn({"args": ["engine"]}, d.calls())

    def test_key_and_configuration(self):
        with display("first", "940x600", theme="catppuccin-latte") as d:
            self.assertTrue(d.state()["setup"])
            self.assertFalse(d.state()["settings"]["insights"])
            d.click("Paste your OpenAI API key")
            d.keys(text="test-only")
            d.keys("Return")
            d.wait(lambda: "Check key" in d.probe("labels"))
            self.assertFalse(d.state()["busy"])
            d.keys("space", ctrl=True)
            d.until(lambda s: s["phase"] == "listening")
            self.assertTrue((d.work / "saved").exists())
            self.assertNotIn("test-only", str(d.calls()) + d.log.read_text())
            self.assertNotIn("Binding loop", d.log.read_text())
            d.click("mode")
            d.keys("Down", "Return")
            d.until(lambda s: s["settings"]["mode"] == "transcribe" and len(s["panes"]) == 1)
            d.click("source")
            d.keys(text="francais")
            d.keys("Return")
            d.until(lambda s: s["settings"]["source"] == "fr")
            d.click("source")
            d.keys(text="japan")
            d.keys("Return")
            d.until(lambda s: s["problem"] == "unsupported-language" and s["settings"]["source"] == "fr")
            self.assertEqual("listening", d.state()["phase"])
            d.click("Dismiss")
            d.keys("m", ctrl=True)
            d.keys("i", ctrl=True)
            d.click("Connect an agent")
            state = d.until(lambda s: s["notice"] == "promptCopied")
            self.assertIn("Follow along", d.clipboard())
            self.assertIn({"args": ["prompt", "--language", "en", "--proactive"]}, d.calls())
            commands = [{k: v for k, v in row["command"].items() if k != "request"}
                        for row in d.calls() if "command" in row]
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

    def test_delete_selected_session(self):
        with display("history") as d:
            d.keys("Tab", "Down", "Delete")
            d.wait(lambda: any(b["name"] == "Cancel" and b["focused"] for b in d.tools()))
            d.keys("Return", "Return")
            d.until(lambda s: s["page"] == "archive")
            self.assertNotIn("delete", str(d.calls()))
            self.assertEqual(d.calls()[-1]["args"][2], "2026-06-23_090000")
        with display("history") as d:
            d.keys("Tab", "Down", "Delete", "Tab", "Return", "Return")
            d.until(lambda s: s["history"] == 5 and not s["fetching"])
            self.assertTrue(any(b["name"] == "Delete" for b in d.tools()))
            self.assertEqual([c["args"] for c in d.calls() if "delete" in c.get("args", [])],
                             [["sessions", "delete", "2026-06-23_090000"]])
            d.keys("Delete", "Tab", "Escape", "Return")
            d.until(lambda s: s["page"] == "archive")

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
