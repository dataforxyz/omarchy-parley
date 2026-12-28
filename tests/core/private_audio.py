"""Use only null sinks on a private PipeWire server, without hardware monitors."""
import os
import shutil
import subprocess
import time

from support import PrivateHome

PROGRAMS = ("dbus-run-session", "pipewire", "wireplumber", "pipewire-pulse",
            "pactl", "parec", "paplay")


def terminate(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


class PrivateAudio(PrivateHome):
    def setUp(self):
        super().setUp()
        for program in PROGRAMS:
            if not shutil.which(program):
                self.skipTest(f"{program} required for private audio tests")
        bus = subprocess.Popen(["dbus-run-session", "--", "sh", "-c",
                                'echo "$DBUS_SESSION_BUS_ADDRESS"; cat >/dev/null'],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(bus.communicate)
        address = bus.stdout.readline().decode().strip()
        self.assertTrue(address)
        os.environ["DBUS_SESSION_BUS_ADDRESS"] = address
        self.server()

    def server(self):
        self.daemons = []
        for command in (["pipewire"], ["wireplumber", "-p", "policy"], ["pipewire-pulse"]):
            proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            self.daemons.append(proc)
            self.addCleanup(terminate, proc)
            if command == ["pipewire"]:
                self.wait_for(lambda: (self.root / "pipewire-0").is_socket())
        self.wait_for(lambda: self.pactl("info", check=False))
        self.pactl("load-module", "module-null-sink", "sink_name=a")
        self.wait_for(lambda: self.pactl("get-default-sink") == "a")
        self.pactl("load-module", "module-remap-source", "master=a.monitor", "source_name=mic_a")
        self.wait_for(lambda: "mic_a" in self.pactl("list", "short", "sources"))
        self.pactl("set-default-source", "mic_a")
        self.wait_for(lambda: self.pactl("get-default-source") == "mic_a")

    def pactl(self, *args, check=True):
        assert os.environ["PULSE_SERVER"] == f"unix:{self.root}/pulse/native"
        return subprocess.run(["pactl", *args], capture_output=True, timeout=30,
                              text=True, check=check).stdout.strip()

    def wait_for(self, condition):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if result := condition():
                return result
            time.sleep(.04)
        self.fail("private server did not reach expected state")
