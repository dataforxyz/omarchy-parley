"""Runs every test, several at once. Start it with tests/run.

Every test gets its own process, except classes with a setUpClass, which stay together.
It is itself one unittest suite that owns those processes, so tools that schedule test
runs on a shared machine see one suite rather than dozens.
"""
import os
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(os.environ, PYTHONPATH=str(ROOT / "engine"), PYTHONDONTWRITEBYTECODE="1")


def cases(suite):
    for item in suite:
        yield from cases(item) if isinstance(item, unittest.TestSuite) else [item]


def names(folder):
    """Runs in its own process, because folders reuse module names."""
    sys.path.insert(0, str(folder))
    found = {}
    for case in cases(unittest.defaultTestLoader.discover(str(folder), top_level_dir=str(folder))):
        shared = type(case).setUpClass.__func__ is not unittest.TestCase.setUpClass.__func__
        found[case.id().rpartition(".")[0] if shared else case.id()] = None
    print("\n".join(found))


def run(folder, name):
    start = time.monotonic()
    try:
        done = subprocess.run([sys.executable, "-m", "unittest", name], cwd=ROOT / "tests" / folder,
                              env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        code, output = done.returncode, done.stdout + done.stderr
    except subprocess.TimeoutExpired as error:
        code, output = 1, f"{name} is stuck\n{(error.stderr or b'').decode(errors='replace')}"
    return folder, name, code, output, time.monotonic() - start


def pressure():
    """Percent of the last 10 s in which something waited for a CPU."""
    try:
        return float(Path("/proc/pressure/cpu").read_text().split("avg10=")[1].split()[0])
    except (OSError, IndexError, ValueError):
        return 0


def results(wanted, jobs):
    folders = list(dict.fromkeys(item.partition("/")[0] for item in wanted))
    work = []
    for folder in folders:
        parts = [item.partition("/")[2] for item in wanted if item.partition("/")[0] == folder]
        listed = subprocess.run([sys.executable, __file__, ROOT / "tests" / folder],
                                env=ENV, capture_output=True, text=True)
        chosen = [n for n in listed.stdout.split() if any(part in n for part in parts)]
        if listed.returncode or not chosen:
            raise AssertionError(f"No test found for {folder}\n{listed.stderr}")
        work += [(folder, name) for name in chosen]
    with ThreadPoolExecutor(jobs) as pool:
        return folders, list(pool.map(lambda item: run(*item), work))


class Suite(unittest.TestCase):
    def test_everything(self):
        # Mostly waiting, not computing, so eight fit unless the machine is short of CPU.
        jobs = 3 if pressure() > 40 else min(8, os.cpu_count() or 4)
        wanted = os.environ.get("PARLEY_TESTS", "").split() or sorted(
            {p.parent.name for p in (ROOT / "tests").glob("*/test_*.py")})
        start = time.monotonic()
        folders, done = results(wanted, jobs)
        for folder in folders:
            mine = [r for r in done if r[0] == folder]
            failed = sum(bool(r[2]) for r in mine)
            slowest = max(mine, key=lambda r: r[4])
            print(f"{'FAIL' if failed else 'ok  '} {folder}: {len(mine)} runs, {failed} failed, "
                  f"slowest {slowest[1].split('.', 1)[-1]} {slowest[4]:.1f} s")
        print(f"{time.monotonic() - start:.1f} s with {jobs} at a time", flush=True)
        for folder, name, code, output, _ in done:
            with self.subTest(folder=folder, name=name):
                self.assertEqual(code, 0, output)


if __name__ == "__main__":
    names(Path(sys.argv[1]))
