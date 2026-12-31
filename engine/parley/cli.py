"""Terminal and shell entry points. All live actions use the same Session."""
import argparse
import asyncio
import json
import os
import subprocess
import sys
import termios
from dataclasses import asdict

from . import agent, audio_test, core, engines, keys, localsetup, paths, sessions, settings, speakers
from .engines.base import EngineConfig, EngineError


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes all unknown arguments (possibly a pasted key).
        self.print_usage(sys.stderr)
        self.exit(2, "Invalid command or arguments. See parley --help.\n")


def _run(args):
    config, lost = settings.read()
    if lost and getattr(args, "engine", None) is None:
        print("Parley's settings cannot be read. Choose an engine again in Setup, or with "
              "parley settings set engine=ID", file=sys.stderr)
        return 1
    for key in settings.LIVE:
        value = getattr(args, key, None)
        if value is not None:
            if not settings.valid(key, value):
                return 2
            config[key] = value
    terminal = args.command == "listen" and not args.json
    return asyncio.run(core.run(config, getattr(args, "device", None), terminal))


def _control(args):
    command = {"cmd": args.command}
    if getattr(args, "state", None):
        command["on"] = args.state == "on"
    result = sessions.request(command)
    if args.json:
        print(json.dumps(result))
    elif result["ok"]:
        if args.command == "status":
            print(sessions.clean(f'{result["id"]}  {result["state"]}  {result["settings"]["engine"]}'))
        elif args.command == "mic":
            print("Microphone", "on" if result["mic"] else "off")
    else:
        print(sessions.clean(result["code"]), file=sys.stderr)
    if not result["ok"]:
        return 3 if result["code"] == "not-running" else 1
    return 0


def _summon(args):
    payload = json.dumps({"action": args.command}, separators=(",", ":"))
    try:
        result = subprocess.run(["omarchy-shell", "shell", "summon", paths.PLUGIN_ID, payload],
                                capture_output=True, timeout=10)
        if not result.returncode and result.stdout.strip() == b"ok":
            return 0
    except (OSError, subprocess.TimeoutExpired):
        pass
    print("Install or enable Parley in the Omarchy plugin settings, then try again.",
          file=sys.stderr)
    return 1


def _settings(args):
    if args.action == "set":
        changes = {}
        for entry in args.changes:
            name, sep, value = entry.partition("=")
            if not sep:
                return 2
            try:
                changes[name] = json.loads(value)
            except ValueError:
                changes[name] = value
        try:
            result = settings.update(changes)
        except ValueError:
            print("Invalid settings", file=sys.stderr)
            return 2
    else:
        result = settings.load()
        if name := getattr(args, "name", None):
            if name not in result:
                return 3
            result = result[name]
    if args.json:
        print(json.dumps(result))
    elif isinstance(result, dict):
        for name, value in result.items():
            print(sessions.clean(name), "=", json.dumps(value))
    else:
        print(sessions.clean(result) if isinstance(result, str) else json.dumps(result))
    return 0


async def _engine_info():
    async def key_status(provider):
        status, _ = await keys.lookup(provider)
        return status

    available = engines.load().values()
    providers = sorted({e.info.provider for e in available if e.info.provider})
    results = await asyncio.gather(*(key_status(p) for p in providers))
    statuses = dict(zip(providers, results))
    return [dict(asdict(e.info), available=e.available(), key=statuses.get(e.info.provider))
            for e in available]


def _engines(args):
    result = asyncio.run(_engine_info())
    if args.json:
        print(json.dumps(result))
    else:
        for item in result:
            name = f'{item["id"]}  {item["label"]}'
            key = "  key " + item["key"] if item["key"] else ""
            print(sessions.clean(f'{name}  {item["available"] or "ready"}{key}'))
    return 0


def _read_key():
    if not sys.stdin.isatty():
        return sys.stdin.buffer.readline(16385)
    old = termios.tcgetattr(0)
    hidden = old.copy()
    hidden[3] &= ~termios.ECHO
    try:
        termios.tcsetattr(0, termios.TCSANOW, hidden)
        print("API key (hidden) ", end="", file=sys.stderr, flush=True)
        return sys.stdin.buffer.readline(16385)
    finally:
        termios.tcsetattr(0, termios.TCSANOW, old)
        print(file=sys.stderr)


def _key(args):
    provider = args.provider
    if args.action == "status":
        status, _ = asyncio.run(keys.lookup(provider))
    else:
        secret = _read_key() if args.action == "set" else None
        if secret is not None and (len(secret) > 16384 or not secret.strip()):
            return 2
        status = asyncio.run(keys.change(provider, secret))
    if args.json:
        print(json.dumps({"provider": provider, "key": status}))
    else:
        print("Keyring unavailable or locked" if status == "unavailable" else status)
    return int(status == "unavailable")


def _check_key(args):
    engine = engines.load().get(args.engine)
    probe = getattr(engine, "check_translation" if args.test_translation else "check", None)
    if not probe or not engine.info.provider or (args.test_translation and args.mode != "translate"):
        return 2

    async def check():
        engines.validate(engine.info, args.mode, args.source, args.target)
        status, key = await keys.lookup(engine.info.provider)
        if not key:
            raise EngineError("keyring" if status == "unavailable" else "no-key")
        config = EngineConfig(args.mode, args.source, args.target, "them", key)
        async with asyncio.timeout(10):
            return await probe(config)

    try:
        result = asyncio.run(check())
    except (EngineError, TimeoutError) as error:
        code = error.code if isinstance(error, EngineError) else "network"
        print(json.dumps({"type": "error", "code": code}) if args.json else code)
        return 1
    print(json.dumps({"type": "done", "result": result}) if args.json else result)
    return 0


def _sessions(args):
    if args.action == "delete":
        for session_id in args.ids:
            try:
                sessions.delete(session_id)
            except BlockingIOError:
                print("Cannot delete the live session", file=sys.stderr)
                return 1
            except FileNotFoundError:
                return 3
        return 0
    if args.action == "show":
        try:
            result = list(sessions.events(args.id, max_bytes=args.max_bytes))
        except OverflowError:
            print("Session exceeds the requested byte limit", file=sys.stderr)
            return 4
        if args.json:
            print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
        else:
            for item in sessions.ordered(result):
                print(sessions.readable(item))
    else:
        query = getattr(args, "text", "")
        if query == "-":
            raw = sys.stdin.buffer.read(65537)
            if len(raw) > 65536:
                return 2
            query = raw.decode("utf-8").removesuffix("\n")
        result = sessions.list_sessions(query)
        if args.json:
            print(json.dumps(result))
        else:
            for item in result:
                print(sessions.clean(f'{item["id"]}  {item["engine"]}  {item["preview"]}'))
    return 0 if result or args.action in (None, "list") else 3


def main():
    parser = Parser(
        prog="parley",
        description="Live captions and translation for computer audio.",
        epilog=("Run 'parley <command> --help' for details. API keys are read from hidden "
                "terminal input or stdin and stored in the system keyring."),
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name, func, summary, group=commands):
        cmd = group.add_parser(name, help=summary, description=summary)
        cmd.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print machine-readable JSON")
        cmd.set_defaults(func=func)
        return cmd

    add("open", _summon, "open or focus the Parley window")
    add("start", _summon, "open Parley and start captions")
    add("stop", _control, "stop listening")
    add("status", _control, "show the current session and engine")
    add("mic", _control, "toggle the microphone for this call, or set it on or off").add_argument(
        "state", nargs="?", choices=("on", "off"))
    add("engines", _engines, "list engines and key status")
    listen = add("listen", _run, "caption computer audio in the terminal with optional overrides")
    listen.add_argument("--engine", help="engine ID from 'parley engines'")
    listen.add_argument("--mode", choices=("transcribe", "translate"))
    listen.add_argument("--source", help="spoken language code or auto")
    listen.add_argument("--target", help="translation language code")
    listen.add_argument("--device", help="PulseAudio source instead of the default output monitor")
    listen.add_argument("--mic", action=argparse.BooleanOptionalAction, help="include your microphone")
    add("engine", _run, "run the window’s JSON event stream with saved settings")
    audio_test_parser = add("test-audio", audio_test.run, "check computer audio, microphone, or speakers")
    audio_test_parser.add_argument("kind", choices=("output", "mic", "speakers"))
    audio_test_parser.add_argument("--playback", action="store_true",
                                   help="play the captured microphone sample at low volume")
    cfg = add("settings", _settings, "read or change saved settings").add_subparsers(dest="action")
    add("open", _summon, "open Parley settings and audio tests", cfg)
    add("get", _settings, "show settings", cfg).add_argument("name", nargs="?")
    add("set", _settings, "save settings", cfg).add_argument("changes", nargs="+", metavar="NAME=VALUE")
    key = add("key", _key, "manage provider keys in the system keyring").add_subparsers(dest="action", required=True)
    for action, summary in [("status", "check whether a key is set"), ("clear", "remove a key"),
                            ("set", "read a key from hidden terminal input or one line of stdin")]:
        add(action, _key, summary, key).add_argument("provider", help="openai or google")
    check = add("check", _check_key, "check the saved key with the selected cloud engine without audio", key)
    check.allow_abbrev = False
    check.add_argument("--test-translation", action="store_true",
                       help="OpenAI Phrases only: translate a fixed greeting instead of looking up models (may cost credit)")
    for name in ("engine", "mode", "source", "target"):
        check.add_argument(name)
    saved = add("sessions", _sessions, "find and manage saved transcripts").add_subparsers(dest="action")
    add("list", _sessions, "list saved sessions", saved)
    add("search", _sessions, "search transcripts, using - to read privately from stdin", saved).add_argument("text")
    show = add("show", _sessions, "print a transcript", saved)
    show.add_argument("id", type=paths.session_id)
    show.add_argument("--max-bytes", type=int, help="refuse larger session files before reading them")
    delete = add("delete", _sessions, "delete sessions and their recordings permanently", saved)
    delete.add_argument("ids", nargs="+", type=paths.session_id)
    for module in (agent, localsetup, speakers):
        module.add_commands(commands)

    args = argparse.Namespace(json=False, interrupt_exit=1)
    try:
        try:
            parser.parse_args(namespace=args)
            return args.func(args)
        finally:
            if sys.stdout:  # A launcher may have closed fd 1. Help exits during parsing.
                sys.stdout.flush()
    except BrokenPipeError:
        # The reader has gone away. Don't flush into the closed pipe again at exit.
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 0
    except ValueError:
        print("Invalid value", file=sys.stderr)
        return 2
    except agent.SessionUnavailable as error:
        print(error, file=sys.stderr)
        return 1
    except OSError:
        print("Cannot access the requested file or program", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return args.interrupt_exit
