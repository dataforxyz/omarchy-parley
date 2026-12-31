"""Headless Omarchy with a private runtime, home, display and process groups."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess as sp
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OMARCHY = Path("/usr/share/omarchy")
PLUGIN = "dataforxyz.parley"


def virtual_pointer(path):
    """Give headless seat0 a pointer capability so Qt receives swaymsg input.

    Bind zwlr_virtual_pointer_manager_v1 on the private Wayland socket. No
    system input device, root, or extra Python/Wayland bindings required.
    """
    connection = socket.socket(socket.AF_UNIX)
    connection.settimeout(5)
    connection.connect(str(path))
    def request(obj, opcode, payload):
        connection.sendall(struct.pack("IHH", obj, opcode, 8 + len(payload)) + payload)
    request(1, 1, struct.pack("I", 2))  # wl_display.get_registry
    request(1, 0, struct.pack("I", 3))  # wl_display.sync
    while True:
        obj, op, size = struct.unpack("IHH", connection.recv(8, socket.MSG_WAITALL))
        body = connection.recv(size - 8, socket.MSG_WAITALL)
        if obj == 3:
            raise RuntimeError("No virtual pointer support in sway")
        if obj == 2 and op == 0 and body[8:].startswith(b"zwlr_virtual_pointer_manager_v1\0"):
            request(2, 0, body[:-4] + struct.pack("II", 1, 4))  # wl_registry.bind
            request(4, 0, struct.pack("II", 0, 5))  # create_virtual_pointer
            return connection


class Display:
    def __init__(self, work, scene, size, scale, theme, language):
        self.work = work
        self.scene = scene
        self.host = scene in ("host", "host-recording", "host-idle")
        self.processes = []
        self.log = work / "render.log"
        self.config = work / "shell"
        shutil.copytree(OMARCHY / "shell", self.config)
        home = work / "home"
        config = home / ".config/omarchy"
        config.mkdir(parents=True)
        (config / "language").write_text(language)
        (config / "shell.json").write_text(json.dumps({
            "version": 1, "bar": {"position": "top", "background": "solid", "layout": {
                "left": [], "center": [], "right": [{"id": PLUGIN}]}}, "plugins": []}))
        current = home / ".local/state/omarchy/current/theme"
        current.mkdir(parents=True)
        for file in (OMARCHY / "themes" / Path(theme).name).glob("*.toml"):
            shutil.copy(file, current)
        assert (current / "colors.toml").exists(), f"Unknown theme {theme}"
        plugin = config / "plugins" / PLUGIN if self.host else self.config / "parley"
        (plugin / "bin").mkdir(parents=True)
        shutil.copy(HERE / "parley", plugin / "bin/parley")
        for path in [*ROOT.glob("*.qml"), ROOT / "manifest.json"]:
            shutil.copy(path, plugin)
        for folder in ["ui", "i18n"]:
            shutil.copytree(ROOT / folder, plugin / folder)
        if self.host:
            # The native window can already be mapped when the middle-click
            # arrives. Observe the popup itself in this disposable copy.
            workspace = plugin / "ui/Workspace.qml"
            workspace.write_text(workspace.read_text().replace(
                "Preferences {", 'Preferences { onOpened: console.log("Parley Settings opened");'))
        else:
            shutil.copy(HERE / "Scene.qml", self.config / "shell.qml")
            panel = plugin / "Window.qml"
            panel.write_text(panel.read_text().replace("id: panel", "id: panel\n  property alias workspace: body.item"))
        self.width, self.height = map(int, size.split("x"))
        self.scale = scale
        self.sway_config = work / "sway.conf"
        self.sway_config.write_text(
            f"output HEADLESS-1 mode {self.width}x{self.height} scale {scale}\n"
            "default_border none\nseat seat0 fallback true\nfocus_follows_mouse no\n")
        self.env = dict(PATH="/usr/bin:/bin", HOME=str(home), XDG_RUNTIME_DIR=str(work),
                        LANG="C.UTF-8", XDG_CONFIG_HOME=str(home / ".config"),
                        OMARCHY_PATH=str(OMARCHY), WLR_BACKENDS="headless",
                        WLR_LIBINPUT_NO_DEVICES="1", WLR_RENDERER="pixman",
                        QT_QUICK_BACKEND="software", QT_QPA_PLATFORM="wayland",
                        DBUS_SESSION_BUS_ADDRESS="unix:path=" + str(work / "no-session"),
                        DBUS_SYSTEM_BUS_ADDRESS="unix:path=" + str(work / "no-system"),
                        PARLEY_TEST_HOME=str(work), PARLEY_SCENE=scene)

    def spawn(self, *args):
        with self.log.open("ab") as f:
            p = sp.Popen(args, cwd=self.work, env=self.env, stdout=f, stderr=f, start_new_session=True)
        self.processes.append(p)
        return p

    def run(self, *args, check=True):
        r = sp.run(args, env=self.env, cwd=self.work, capture_output=True, text=True, timeout=30)
        if check and r.returncode:
            raise RuntimeError(f"{args[0]} failed: {r.stderr[:400]} {r.stdout[:400]}")
        return r.stdout.strip()

    def wait(self, condition):
        # Allow 30 seconds of polling. A suspended suite may wake up much
        # later, before its compositor has had a chance to resume.
        for _ in range(500):
            for p in self.processes:
                if p.poll() is not None:
                    raise RuntimeError(f"{p.args[0]} exited with {p.returncode}")
            result = condition()
            if result:
                return result
            time.sleep(.06)
        raise TimeoutError("No ready signal from headless shell")

    def ipc(self, *args, check=True):
        return self.run("qs", "ipc", "--pid", str(self.shell.pid), "call", *args, check=check)

    def state(self):
        try:
            return self.probe("read")
        except (FileNotFoundError, ConnectionRefusedError, TimeoutError):
            return {}

    def probe(self, command):
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(30)
            client.connect(str(self.work / "probe.sock"))
            client.sendall(command.encode() + b"\n")
            with client.makefile() as stream:
                return json.loads(stream.readline())

    def event(self, kind, **fields):
        return self.probe(json.dumps(dict(v=1, t=time.time(), type=kind, **fields)))

    def tools(self):
        return self.probe("tools")

    def clipboard(self):
        return self.wait(lambda: self.run("wl-paste", "--no-newline", check=False))

    def click(self, name):
        # Bindings change before Qt lays out a newly visible row. Wait until
        # the control has a stable position before moving the pointer there.
        last = None
        def placed():
            nonlocal last
            current = next((b for b in self.tools() if b["name"] == name and b["enabled"]), None)
            if current and last == current:
                return current
            last = current
        button = self.wait(placed)
        self.pointer(button["x"], button["y"], "press button1", "release button1")

    def until(self, condition):
        def ready():
            state = self.state()
            return state if state and condition(state) else None
        return self.wait(ready)

    def pointer(self, x, y, *buttons):
        # Sway's seat emulation is confined to our private Wayland display.
        now = int(time.monotonic() * 1000) & 0xffffffff
        # motion_absolute, then frame, on the pointer created above.
        self.device.sendall(struct.pack("IHHIIIII", 5, 1, 28, now,
            int(x * self.scale), int(y * self.scale), self.width, self.height) +
            struct.pack("IHH", 5, 4, 8))
        if buttons:
            time.sleep(.02)
            self.run("swaymsg", "; ".join(f"seat seat0 cursor {button}" for button in buttons))
        time.sleep(.06)

    def keys(self, *keys, ctrl=False, text=None):
        seq = ["wtype", "-s", "35"]
        if ctrl:
            seq += ["-M", "ctrl"]
        for key in keys:
            seq += ["-k", key]
        if ctrl:
            seq += ["-m", "ctrl"]
        if text is not None:
            seq += ["--", text]
        self.run(*seq)

    def toggle_bar_icon(self, key="Return", visit=1):
        self.wait(lambda: self.log.read_text().count("Parley Settings opened") == visit)
        self.wait(lambda: '"Parley"' in self.run("swaymsg", "-rt", "get_tree"))
        self.keys("Tab", "Tab", "Tab", key)

    def calls(self):
        path = self.work / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def start(self):
        self.spawn("sway", "-c", str(self.sway_config))
        self.env["SWAYSOCK"] = str(self.wait(lambda: next(self.work.glob("sway-ipc.*.sock"), None)))
        self.env["WAYLAND_DISPLAY"] = self.wait(
            lambda: next((p.name for p in self.work.glob("wayland-*") if p.is_socket()), None))
        self.device = virtual_pointer(self.work / self.env["WAYLAND_DISPLAY"])
        self.spawn("wtype", "-s", "300000")
        self.shell = self.spawn("quickshell", "--no-color", "-p", str(self.config))
        if self.scene == "host-idle":
            def widget():
                bar = self.ipc("shell", "debugBarGeometry", check=False)
                return PLUGIN in bar and any(item["id"] == PLUGIN and item["itemVisible"] and item["itemWidth"]
                                             for item in json.loads(bar))
            self.wait(widget)
            return
        if self.host:
            self.wait(lambda: self.ipc("shell", "summon", PLUGIN, '{"action":"start"}', check=False) == "ok")
            self.wait(lambda: any(row.get("ready") for row in self.calls()))
        else:
            self.until(lambda s: s["loaded"] and (s["count"] or self.scene in ("empty", "first", "history", "archive", "speakers", "named")))
            if self.scene in ("history", "archive", "speakers", "named"):
                self.keys("h", ctrl=True)
                self.until(lambda s: s["history"] and not s["fetching"])
                if self.scene in ("archive", "speakers", "named"):
                    self.keys("Return")
                    self.until(lambda s: s["page"] == "archive")
            elif self.scene not in ("first", "empty", "crash", "error"):
                self.wait(lambda: any(row.get("ready") for row in self.calls()))
                self.until(lambda s: len(s["panes"]) == 2 and all(p["end"] for p in s["panes"]))
                if self.scene == "incomplete":
                    self.keys("space", ctrl=True)
                    self.until(lambda s: s["phase"] == "idle")
                if self.scene == "scroll":
                    self.pointer(160, 144, "press button4", "press button4", "press button4")
                    self.until(lambda s: not s["panes"][0]["following"])
        self.wait(lambda: '"Parley"' in self.run("swaymsg", "-rt", "get_tree"))

    def capture(self, output):
        time.sleep(.18)  # allow theme fades and the next compositor frame
        self.run("grim", str(Path(output).resolve()))

    def stop(self):
        if hasattr(self, "device"):
            self.device.close()
        for process in reversed(self.processes):
            for sig in [signal.SIGTERM, signal.SIGKILL]:
                try:
                    os.killpg(process.pid, sig)
                except ProcessLookupError:
                    break
                try:
                    process.wait(timeout=2)
                except sp.TimeoutExpired:
                    pass
            process.wait()


@contextmanager
def display(scene="live", size="980x620", scale=1, theme="tokyo-night", language="en", font_size=None):
    with tempfile.TemporaryDirectory(prefix="parley-ui-") as path:
        d = Display(Path(path), scene, size, scale, theme, language)
        if font_size:
            (d.work / "home/.config/omarchy/shell.toml").write_text(f"[font]\nbase-size = {font_size}\n")
        try:
            d.start()
            yield d
        except Exception:
            print(d.log.read_text(errors="replace")[-5000:])
            raise
        finally:
            d.stop()
