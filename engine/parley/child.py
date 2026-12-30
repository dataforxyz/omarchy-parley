"""Keep device and keyring helpers tied to the lifetime of the CLI."""
import os
import sys

if __name__ == "__main__":
    # Install the Linux parent-death signal in a fresh interpreter. Running
    # Python in Popen's preexec_fn is unsafe with threads (e.g. a DNS lookup).
    import ctypes
    import signal

    pr_set_pdeathsig = 1
    if ctypes.CDLL(None).prctl(pr_set_pdeathsig, signal.SIGKILL, 0, 0, 0):
        raise SystemExit(125)  # secret-tool reserves 1 for a missing key.
    if os.getppid() != int(sys.argv[1]):  # parent died before prctl
        raise SystemExit(1)
    if sys.argv[2] == "pactl":
        os.environ["LC_ALL"] = "C"
    os.execvp(sys.argv[2], sys.argv[2:])

import asyncio
from asyncio.subprocess import DEVNULL, PIPE
from contextlib import asynccontextmanager


@asynccontextmanager
async def child(*command, stdin=DEVNULL, stdout=PIPE, stderr=DEVNULL):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-IBS", __file__, str(os.getpid()), *command,
        stdin=stdin, stdout=stdout, stderr=stderr)
    try:
        yield proc
    finally:
        if proc.returncode is None:
            proc.kill()
        if proc.stdout is None:
            await proc.wait()
        else:
            await proc.communicate()
