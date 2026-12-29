"""Opt-in CPU runtime. Only this command downloads anything."""

import errno
import fcntl
import hashlib
import http.client
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path

from . import paths
from .local_artifacts import MODELS, SPEAKER_MODELS, speaker_wheels, wheels


def _artifacts(kind):
    if kind == "speakers":
        return speaker_wheels(), SPEAKER_MODELS
    return wheels(), MODELS


def locations(kind="local"):
    base = paths.data_dir()
    folder = "speakers-v1" if kind == "speakers" else "local-v1"
    return base / "runtime" / folder, base / "models" / folder


def _linked(root, name):
    path = Path(name)
    return any((root / part).is_symlink() for part in (path, *path.parents))


def _signature(kind):
    packages, files = _artifacts(kind)
    return hashlib.sha256("".join(f.sha256 for f in packages + files).encode()).hexdigest()


def ready(kind="local") -> bool:
    """No imports, hashing large files, network access or directory creation."""
    runtime, models = locations(kind)
    packages, files = _artifacts(kind)
    try:
        marker = runtime / ".ready"
        if (not packages or any(p.is_symlink() for p in
                                (runtime.parent, runtime, models.parent, models, marker))
                or not marker.is_file() or marker.stat().st_size != 64
                or marker.read_text() != _signature(kind)):
            return False
        lib = runtime / "lib"
        if _linked(runtime, "lib") or any(_linked(models, f.name) for f in files):
            return False
        if not all((models / f.name).is_file() and (models / f.name).stat().st_size == f.size
                   for f in files):
            return False
        if kind == "speakers":
            checks = ("sherpa_onnx/__init__.py", "sherpa_onnx/lib/_sherpa_onnx.*.so",
                      "sherpa_onnx/lib/libonnxruntime.so")
        else:
            checks = ("numpy/__init__.py", "ctranslate2/__init__.py", "sentencepiece/__init__.py",
                      "yaml/__init__.py", "ctranslate2/_ext.*.so", "numpy/_core/_multiarray_umath.*.so",
                      "sentencepiece/_sentencepiece.*.so")
        if any(os.path.islink(os.path.join(folder, name))
               for folder, folders, names in os.walk(runtime) for name in folders + names):
            return False
        return all(any(p.is_file() for p in lib.glob(pattern)) for pattern in checks)
    except (OSError, UnicodeError):
        return False


def _status(kind):
    runtime, models = locations(kind)
    packages, files = _artifacts(kind)
    return dict(ready=ready(kind), bytes=sum(f.size for f in packages + files),
                runtime=str(runtime), models=str(models))


@contextmanager
def _lock():
    # Serialize installs and removal without leaving a lock file in the data dir.
    base = paths.data_dir()
    base.mkdir(parents=True, mode=0o700, exist_ok=True)
    with paths.folder(base) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _directory(path):
    if path.is_symlink():
        raise ValueError("Refusing a symbolic link in the local engine directory.")
    path.mkdir(mode=0o700, exist_ok=True)


def _new(path):
    return os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "wb")


def _atomic(path, content):
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    with _new(tmp) as out:
        out.write(content)
    tmp.replace(path)


class _Tree:
    """Record names *before* writing them, including on interrupted installs."""

    def __init__(self, root, create):
        self.root = root
        self.index = root / ".files"
        if root.parent.is_symlink() or root.is_symlink() or self.index.is_symlink():
            raise ValueError("Refusing a symbolic link in the local engine directory.")
        self.created = [name for name, path in (("parent", root.parent), ("root", root))
                        if not path.exists()]
        if create:
            _directory(root.parent)
            _directory(root)
        if self.index.is_file():
            index = json.loads(self.index.read_bytes())
            if (not isinstance(index, dict) or not isinstance(index.get("files"), list)
                    or not all(isinstance(name, str) for name in index["files"])
                    or not isinstance(index.get("created"), list)):
                raise ValueError("Invalid local engine file inventory.")
            self.names = set(index["files"])
            self.created = index["created"]
        elif root.exists() and any(p.name != ".files.tmp" for p in root.iterdir()):
            raise ValueError("This directory does not belong to Parley's local engine.")
        else:
            self.names = set()

    def reserve(self, names):
        new = set(names) - self.names
        for name in new:
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("Invalid local engine file name.")
            path = self.root / name
            if path.exists() or path.is_symlink():
                raise ValueError("Refusing to overwrite an unrelated file.")
        self.names.update(new)
        inventory = dict(files=sorted(self.names), created=self.created)
        _atomic(self.index, json.dumps(inventory).encode())

    def destination(self, name):
        relative = Path(name)
        if name not in self.names or relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Unregistered local engine file.")
        for parent in reversed(relative.parents):
            _directory(self.root / parent)
        return self.root / relative

    def remove(self):
        if not self.root.exists():
            return
        # Walk the actual tree without following links. Never construct a deletion
        # path from the on-disk inventory, which may have been edited.
        names = self.names | {".files.tmp"}
        directories = {parent for name in names for parent in Path(name).parents}
        for folder, _, files in os.walk(self.root, topdown=False):
            for filename in files:
                path = Path(folder) / filename
                if str(path.relative_to(self.root)) in names:
                    path.unlink()
            if Path(folder) != self.root and Path(folder).relative_to(self.root) in directories:
                _prune(Path(folder))
        self.index.unlink(missing_ok=True)
        if "root" in self.created:
            _prune(self.root)
        if "parent" in self.created:
            _prune(self.root.parent)


def _prune(path):
    try:
        path.rmdir()
    except OSError as exc:
        if exc.errno != errno.ENOTEMPTY:
            raise


def _fetch(tree, item, progress, damaged):
    path = tree.destination(item.name)
    if path.is_file() and not path.is_symlink() and path.stat().st_size == item.size:
        if _digest(path) == item.sha256:
            progress(item.size)
            return
    damaged()
    part = tree.root / ".part"
    part.unlink(missing_ok=True)
    digest = hashlib.sha256()
    count = 0
    with urllib.request.urlopen(item.url, timeout=30) as source, _new(part) as out:
        while chunk := source.read(1024 * 1024):
            count += len(chunk)
            if count > item.size:
                raise ValueError("Download larger than expected.")
            out.write(chunk)
            digest.update(chunk)
            progress(count)
    if count != item.size or digest.hexdigest() != item.sha256:
        raise ValueError(f"Size or SHA-256 mismatch for {item.name}.")
    part.replace(path)


def _unpack(tree, wheel):
    # These pinned wheels store all imports at the root. No pip, setup hooks,
    # console scripts or .pth processing are needed.
    with zipfile.ZipFile(tree.root / wheel.name) as archive:
        files = [p for p in archive.infolist() if not p.is_dir()]
        tree.reserve("lib/" + p.filename for p in files)
        for member in files:
            dest = tree.destination("lib/" + member.filename)
            dest.unlink(missing_ok=True)
            with archive.open(member) as source, _new(dest) as out:
                shutil.copyfileobj(source, out)


def _digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _intact(root):
    """Compare the unpacked packages with what was unpacked at first."""
    try:
        sums = json.loads((root / ".sums").read_bytes())
        return bool(sums) and all(not _linked(root, name) and _digest(root / name) == digest for name, digest in sums.items())
    except (OSError, ValueError, AttributeError):
        return False


def _install(kind, progress):
    packages, files = _artifacts(kind)
    if not packages:
        raise ValueError("Local setup needs CPython 3.12–3.14 on x86_64 or aarch64.")
    # Asking for setup again checks every byte, and repairs what was damaged.
    sound = ready(kind) and _intact(locations(kind)[0])
    runtime, models = [_Tree(root, create=True) for root in locations(kind)]
    runtime.reserve([".ready", ".ready.tmp", ".sums", ".sums.tmp", ".part", *(f.name for f in packages)])
    models.reserve([".part", *(f.name for f in files)])
    marker = runtime.root / ".ready"

    def damaged():  # unusable from now on, even if the repair fails
        marker.unlink(missing_ok=True)

    if not sound:
        damaged()
    done = 0
    for tree, artifacts in ((runtime, packages), (models, files)):
        for item in artifacts:
            if tree is models or not sound:
                _fetch(tree, item, lambda n: progress(item.name, done + n), damaged)
            done += item.size
    if sound:
        if not marker.exists():
            _atomic(marker, _signature(kind).encode())
        return
    for wheel in packages:
        _unpack(runtime, wheel)
        (runtime.root / wheel.name).unlink()
    sums = {name: _digest(runtime.root / name) for name in runtime.names if name.startswith("lib/")}
    _atomic(runtime.root / ".sums", json.dumps(sums).encode())
    _atomic(marker, _signature(kind).encode())
    if not ready(kind):
        raise ValueError("Local runtime is incomplete.")


def _run(args):
    kind = args.kind
    status = _status(kind)
    if args.status:
        print(json.dumps(status))
        return 0
    total = status["bytes"]

    def progress(name, count):
        if args.json:
            print(json.dumps(dict(type="progress", file=name, downloaded=count, bytes=total)),
                  flush=True)
        else:
            print(f"\r{count / 1e6:.0f} / {total / 1e6:.0f} MB", end="", flush=True)

    try:
        action = "Remove" if args.remove else "Download"
        if not args.json or not args.yes:
            size = "" if args.remove else f" ({total / 1e6:.1f} MB download)"
            print(f'{action} Parley {kind}{size}\n'
                  f'{status["runtime"]}\n{status["models"]}', file=sys.stderr)
        if not args.yes:
            print("Continue? [y/N] ", file=sys.stderr, end="", flush=True)
            if sys.stdin.readline().strip().lower() not in ("y", "yes"):
                raise ValueError("Cancelled.")
        if not args.remove or paths.data_dir().exists():
            with _lock():
                if args.remove:
                    for tree in [_Tree(root, create=False) for root in locations(kind)]:
                        tree.remove()
                else:
                    _install(kind, progress)
    except (OSError, ValueError, http.client.HTTPException, zipfile.BadZipFile, KeyboardInterrupt) as exc:
        detail = "Local setup failed. Please retry."
        if isinstance(exc, ValueError):
            detail = str(exc)
        elif isinstance(exc, (urllib.error.URLError, http.client.HTTPException, TimeoutError)):
            detail = "Download failed. Check your connection and rerun setup."
        elif isinstance(exc, BlockingIOError):
            detail = "Another local setup is running."
        elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            detail = "Not enough disk space. Free some space and rerun setup."
        if args.json:
            print(json.dumps(dict(type="error", detail=detail)))
        else:
            print(f"\n{detail}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(dict(type="done", ready=not args.remove)))
    else:
        print(f"\nParley {kind} removed." if args.remove else f"\nParley {kind} ready.")
    return 0


def add_commands(subparsers):
    setup = subparsers.add_parser("setup", help="install or remove optional local models")
    choices = setup.add_subparsers(required=True, dest="kind")
    for kind, label in (("local", "Private CPU engine"), ("speakers", "Identify recorded speakers")):
        _options(choices.add_parser(kind, help=label, description=label + ". Review the download size before confirming."))


def _options(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--status", action="store_true", help="Print installation status as JSON")
    group.add_argument("--remove", action="store_true", help="Remove the models and runtime, keeping saved sessions")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation")
    parser.add_argument("--json", action="store_true", help="Print machine-readable progress")
    parser.set_defaults(func=_run)
