"""Use only null sinks on a private PipeWire server, without hardware monitors."""
import fcntl
import os
import shutil
import subprocess
import tempfile
import threading
import time
from contextlib import suppress

from support import PrivateHome

PROGRAMS = ("dbus-run-session", "pipewire", "wireplumber", "pipewire-pulse",
            "pactl", "parec", "paplay")


SLOTS = 4  # audio is real time, so more servers at once would starve each other


def reserve():
    """Wait for one of a few machine-wide places. Closing the file gives it back."""
    names = [os.path.join(tempfile.gettempdir(), f"parley-audio-test-{os.getuid()}-{n}")
             for n in range(SLOTS)]
    files = [os.open(name, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600) for name in names]
    try:
        while True:
            for fd in files:
                with suppress(BlockingIOError):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    files.remove(fd)
                    return fd
            time.sleep(.05)
    finally:
        for fd in files:
            os.close(fd)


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
        self.addCleanup(os.close, reserve())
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
        self.wait_for(self.steady)

    def steady(self):
        """Audio can stall just after startup. Leave one reader on, so the clock keeps running."""
        proc = subprocess.Popen(["parec", "--device=mic_a", "--raw", "--rate=16000", "--channels=1",
                                 "--format=s16le", "--latency-msec=50"],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        stalled = threading.Timer(3, proc.kill)
        stalled.start()
        flowing = len(proc.stdout.read(32000)) == 32000  # one second
        stalled.cancel()
        if not flowing:
            terminate(proc)
            proc.stdout.close()
            return False
        drain = threading.Thread(target=lambda: [None for _ in iter(lambda: proc.stdout.read(65536), b"")])
        drain.start()
        self.addCleanup(proc.stdout.close)
        self.addCleanup(drain.join)
        self.addCleanup(terminate, proc)
        return True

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
