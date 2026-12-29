"""Minimal pipe peer used by test_engine. Never touches an installed model."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from parley.local_worker import _parent_guard

_parent_guard(int(sys.argv[1]))
print('{"ready":true}', flush=True)
stream = sys.stdin.buffer
while line := stream.readline():
    request = json.loads(line)
    command = stream.read(request["bytes"]).decode()
    if command == "crash":
        os._exit(5)
    if command == "broken":
        print("{", flush=True)
    elif command == "invalid":
        print('{"lang":"es","source":4,"target":null}', flush=True)
    elif command == "large":
        print("x" * 65536, flush=True)
    elif command == "noise":
        print("null", flush=True)
    elif command == "uncertain":
        print('{"missed":true}', flush=True)
    elif command == "untranslated":
        print('{"source":"hola","target":null,"lang":"es"}', flush=True)
    elif command == "unsupported":
        print('{"unsupported":true}', flush=True)
    else:
        if command == "hang":
            time.sleep(60)
        source = request["source"] if request["source"] != "auto" else "es"
        target = request["target"]
        text = command if source == target else "hello" if target else None
        print(json.dumps(dict(source=command, target=text, lang=source)), flush=True)
