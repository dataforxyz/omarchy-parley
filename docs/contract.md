# Parley internals contract

How the pieces meet. Change this file in the same commit as any change to an interface.

## Shape

```
omarchy-shell ── Service.qml ──spawns──> bin/parley engine ──> parec (one per track)
                 │  Window.qml             │ stdin: commands     └─> chosen engine (network or local)
                 │  BarWidget.qml          │ stdout: events
                 │                         └─ sessions/<id>/events.jsonl + control socket
agents, terminal ───── bin/parley tail | follow | insight | sessions ...
```

- One engine process per session. Idle means no process exists.
- The engine stops, drains and exits on: stdin EOF, `stop`, SIGTERM, SIGINT, SIGHUP. So a dead shell can never leave it recording.
- Closing the window stops listening. The bar widget and window share the one Service.
- Python 3.12+ standard library only for the core and all cloud engines. No venv, no pacman packages beyond stock Omarchy (`python3`, `parec`, `pactl`, `secret-tool`). Only the local engine may have an optional, user-approved setup step.
- Must run on x86_64 and aarch64.

## Files on disk

| Path | Content |
|---|---|
| `$XDG_CONFIG_HOME/parley/settings.json` | settings, written only by `parley settings set` |
| `$XDG_DATA_HOME/parley/sessions/<id>/events.jsonl` | durable events, append-only |
| `$XDG_DATA_HOME/parley/sessions/<id>/transcript.txt` | readable text, appended while live, rewritten in order of speech when the session ends |
| `$XDG_DATA_HOME/parley/sessions/<id>/audio-<track>.wav` | only if saving audio is on, see [Saved audio](#saved-audio-and-speakers) |
| `$XDG_DATA_HOME/parley/sessions/<id>/speakers.json` | only after identifying speakers |
| `$XDG_DATA_HOME/parley/models/`, `.../runtime/` | local engine only |
| `$XDG_RUNTIME_DIR/parley/engine.lock`, `control.sock` | single instance lock, control socket |

Directories 0700, files 0600. `<id>` is `YYYY-MM-DD_HHMMSS` local time, with `-2` etc. on collision. Any id from outside must match `^[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{6}(-[0-9]+)?$` before touching a path. A session folder is created only when the first words arrive, so an empty one never exists. `engine/parley/paths.py` is the only place that builds paths.

## Events

One JSON object per line, UTF-8. Every event has `v` (1), `type` and `t` (Unix seconds, float). A session keeps one clock (`clock.now()`) that includes sleep and ignores corrections of the system clock, so times never run backwards. Readers ignore unknown types and fields. All text is untrusted.

`track` is `them` (computer audio) or `me` (microphone). `side` is `source` or `target`. **The two sides are independent streams**: do not pair them by order. `pair` is present only when an engine really knows that two segments match.

| type | where | fields |
|---|---|---|
| `session.started` | both | `id`, `engine`, `mode`, `source`, `target`, `mic`, `saveAudio` (what this session set out to do; `recording` says what happens), `path` (stdout only) |
| `config` | both | same fields, after a live change |
| `state` | stdout | `state`: `starting`, `listening`, `paused` (long silence, nothing is being sent), `reconnecting`, `stopping` ; optional `code`, `detail` |
| `partial` | stdout | `seg`, `track`, `side`, `start`, `text` (empty withdraws it): the whole text so far for this segment, replacing the previous one |
| `segment` | both | `seg`, `track`, `side`, `text`, `start`, `end`, optional `pair`, `lang`: final text, replaces the partial with the same `seg` |
| `insight` | both | `id`, `text`, `from` |
| `usage` | stdout, about every 5 s | `seconds` (audio sent, all tracks), `duration` (session length by the clock), `cost` (USD estimate or null) |
| `recording` | stdout | `on`: whether audio is being saved to disk now, sent whenever that changes. The only thing the window may base its recording sign on |
| `audio` | both | `track`, `file`, `start`, `rate`: a saved recording, once per track |
| `error` | both | `code`, `detail` (short, key-free), `fatal` |
| `session.ended` | both | `reason`: `stopped`, `error`, `shell-closed`; `saved` (bool, false if any part could not be saved), `complete` (false if words may be missing anywhere), `seconds`, `duration`, `cost` |

`start` and `end` are when the words were spoken, as nearly as can be known, never when their text arrived later: always within the audio its connection was given, so nothing from a retiring connection can sort after its replacement. `seg` is unique in a session. A segment is finalised at a sentence end or a pause, and never runs past about 20 s. **Events are in the order they were finished, not spoken.** Anything that shows or prints a conversation orders segments by `start`, then `seg`. Sessions are ordered by the `t` of `session.started`, then id, never by id alone.

Error `code` values (the UI translates these; `detail` is only extra): `no-key`, `bad-key`, `no-credit`, `rate-limited`, `network`, `no-audio-device`, `engine-refused`, `not-set-up`, `unsupported-language`, `already-running`, `overloaded` (never fatal: the engine is skipping audio to keep up), `missed` (never fatal: some speech may be missing), `audio-not-saved` and `transcript-not-saved` (never fatal: the disk refused, captions go on), `internal`. Speech is never dropped without one of these last two.

## Engine process stdin

`{"cmd":"stop"}`, `{"cmd":"configure","engine":…,"mode":…,"source":…,"target":…,"mic":…}` (any subset; drains and restarts only the streams it affects, inside the same session: changing `mic` alone leaves the `them` track running). `configure` also takes `"insights":bool`, which applies at once and restarts nothing. A change that cannot work (no key, not set up, unsupported language) is refused: a non-fatal `error`, then a `config` event with the settings still in use, and captions carry on. A refusal that arrives after somebody chose something else is dropped. An optional increasing `"request":n` comes back in `config` events as the last request answered, so a sender knows whether a value that differs from its own was refused or just not reached yet. `"mic":false` stops the recorder at once, before anything else in progress, and the `config` event confirms it; a pending change never brings it back. The recorder keeps running across a change, cut at one moment so that nothing is lost or repeated, and the old connection drains meanwhile. Only a change of provider restarts it. `source` restarts nothing when the mode is not in the engine's `source_modes`. `configure` affects the live session only; the caller saves the setting separately, and the window never saves a change that something else made. `{"cmd":"mic","on":bool}` is `configure` for the microphone alone. Without `on` it switches to the opposite of the last request, and the answer carries the result as `mic`. `{"cmd":"insight","text":…,"from":…}`.

The control socket takes the same commands, one JSON line per connection, plus `{"cmd":"status"}`, and answers one JSON line: `{"ok":true,…}` or `{"ok":false,"code":…}`. `status` returns `id`, `state`, `path`, `t` (the time now by the session's clock), `saving` (false once an event could not be written to disk), settings in use, `usage`, and current `partials`.

## Settings

| key | default | values |
|---|---|---|
| `engine` | `openai-live` | an engine id |
| `mode` | `translate` | `transcribe`, `translate` |
| `source` | `auto` | `auto` or BCP-47 code |
| `target` | `en` | BCP-47 code |
| `mic` | `false` | bool |
| `insights` | `false` | bool; while false the engine refuses `insight` with code `insights-off` |
| `textSize` | `16` | 10 to 40 |
| `split` | `0.5` | 0.15 to 0.85, share given to the original |
| `showSource`, `showTarget` | `true` | bool, never both false |
| `layout` | `auto` | `auto`, `rows`, `columns` |
| `saveAudio` | `false` | bool |
| `setupDone` | `false` | bool |

Unknown keys are kept on write, invalid values fall back to the default on read. Writes are atomic. When a file exists but its `engine` is missing or cannot be read, `settings.read()` says so: `setupDone` reads as false, `engine` and `listen` refuse to start without an explicit `--engine`, and only a write that contains `engine` repairs it, so the default cloud engine never replaces a private choice.

## CLI: `bin/parley`

Every read command takes `--json`. Exit codes: 0 ok, 1 failure, 2 usage, 3 nothing live/found.

| Command | Does | Owner |
|---|---|---|
| `engine` | the engine process | core |
| `listen [--engine --mode --source --target --mic --device]` | same, in a terminal, without the shell | core |
| `stop`, `status` | through the control socket | core |
| `mic [on/off]` | through the control socket; switches the microphone for the live session only | core |
| `open`, `start` | `omarchy-shell shell summon dataforxyz.parley '{"action":"open"/"start"}'`; anything but `ok` is a failure that says how to enable the plugin | core |
| `settings [get [KEY] / set KEY=VALUE…]` | | core |
| `engines` | every engine's info, languages, key status, cost | core |
| `key status/set/clear PROVIDER` | keyring, `service=parley account=<provider>`; `set` reads stdin only | core |
| `sessions [list/show ID/search TEXT/delete ID…]` | `search -` reads the text from stdin | core |
| `setup local [--status / --remove]` | local engine download or removal, asks first unless `--yes` | local |
| `tail [--seconds N / --lines N]` | latest transcript, including current partials when live | agent |
| `follow [--session ID]` | prints segments as they arrive, waits for the next session if none | agent |
| `insight TEXT [--from NAME]` | posts to the live session; `insight -` reads one line from stdin | agent |
| `setup speakers [--status / --remove]` | speaker models, same rules and output as `setup local` | local |
| `speakers ID [--count N / --show / --name N]` | identify or name the speakers in a saved recording | local |
| `prompt [--proactive]` | prints the ready-to-paste agent prompt | agent |
| `mcp` | stdio MCP server | agent |

`cli.py` dispatches; agent commands live in `agent.py`, which exposes `add_commands(subparsers)`. Same for `localsetup.py`.

## Shapes shared between modules

- Subcommands register with `set_defaults(func=fn)`, where `fn(args) -> int` is the exit code.
- `settings.load() -> dict`; `sessions.events(id)` iterates events; `sessions.list_sessions()` is newest first; `sessions.request(command) -> dict` talks to the control socket and returns `{"ok":false,"code":"not-running"}` when nothing is live.
- `seg` and `pair` are increasing integers. `start` and `end` are Unix seconds, in events and in `Phrase`; engines pass a phrase's times through unchanged.
- `status`: settings in use are under `settings`, `path` is the session directory (null before the first words), `partials` is a list of `partial` events.
- `parley engines --json`: a list of objects with every `EngineInfo` field under its Python name, plus `available` (null or an error code) and `key` (`set`, `missing`, `unavailable`, or null when no key is needed).
- `parley key … --json`: `{"provider":…,"key":…}`, never the key itself.
- `parley settings get/set --json`: the whole settings object, or the value for `get KEY`.
- `parley sessions list/search --json`: a list of `{id, t, live, engine, mode, source, target, mic, preview, seconds, duration, cost}`. Older sessions have no `duration`; readers fall back to `seconds`. `show --json`: a list of events.

- `parley setup local --status --json`: `{"ready":bool,"bytes":<total download>,"runtime":<path>,"models":<path>}`.
- `parley setup local --yes --json`: lines of `{"type":"progress","downloaded":N,"bytes":N,"file":…}`, then `{"type":"done","ready":true}` or `{"type":"error","detail":…}`. SIGTERM cancels it, and running it again resumes or restarts safely. `--remove --yes --json` ends with `{"type":"done","ready":false}` or an error.

## Engines

`engine/parley/engines/base.py` is the interface. One file per engine in that folder, found automatically. The core owns capture, silence, reconnecting, segmenting, cost and saving. An engine owns one connection: `run()` is one connection from connect to drained close, and is called again after a pause, a drop or a configure.

- `out.warning(code, detail)` reports a non-fatal problem as an `error` event with `fatal: false`, without reconnecting. The core passes on each code at most once every 30 s.
- `out.turn(side, id, text, final, lang, start, end)` is for providers that revise; `start` and `end` say when it was spoken, once known. The core shows it as one replaceable partial and saves only the final text. `out.text` stays for append-only streams.
- `audio` yields `Chunk`s, bytes that carry the time they were heard. `vad.phrases` takes its times from them.
- **Audio captured for one provider never reaches another.** Waiting audio and the lead-in before speech survive a retry or a handover, and are dropped when the engine changes, with a `missed` warning if they held speech. On a change of provider the recorder is closed and a new one opened, so no sound can end up on the wrong side. That costs a fraction of a second, with a `missed` warning if somebody was speaking.
- `out.handover()` is for a connection that must end soon, such as at a provider's session limit.
- A raised `EngineError` while draining, or a drain cut off by the deadline, gives a `missed` warning and `complete: false`.
- An engine may define `async def aclose()`. The core awaits it once, for at most 3 s, after all its `run()` calls have ended: at session exit and when switching to another engine. A later `run()` must still work. Engines must also clean up by themselves if the process is killed.

- `vad.py` (core) offers `async def phrases(audio, rate, max_seconds=7.0, min_silence=0.45) -> AsyncIterator[Phrase]` with `Phrase(pcm: bytes, start: float, end: float)`, no third-party packages.
- `ws.py` (cloud) offers a small asyncio WebSocket client: TLS verified, `connect(url, headers) `, `send(str)`, async iteration over text messages, `close()`, `HandshakeError(status, body)`. `http.py` (cloud) offers `async def post(...)` with timeout and size limits.
- Test servers: `PARLEY_OPENAI_BASE` and `PARLEY_GOOGLE_BASE` override the API base, and are accepted only when the host is loopback.

## Saved audio and speakers

Off by default. With `saveAudio` on, the core also writes what it records, one file per track: `audio-them.wav` and `audio-me.wav`, 16 kHz mono PCM16, 0600. Sample `n` was heard at `start + n / rate`, where `start` is Unix seconds from the `audio` event. Pauses and lost devices are left as holes in the file, so times stay true and silence takes no disk space. The header may be stale after a crash, so readers go by the size of the file. Turning the microphone off ends its recording at once too. `configure` does not take `saveAudio`; it applies from the next session. Deleting a session deletes its audio.

`speakers.json`: `{"v":1,"tracks":{"them":[{"start":…,"end":…,"speaker":1}, …]},"segments":{"<seg>":1},"names":{"1":"Ana"}}`, written atomically, 0600. Times are Unix seconds. `segments` gives the best speaker for each source and target segment of that track, and leaves out the ones that are unclear. Everything runs on this computer.

- `speakers ID --show --json` prints `speakers.json`, or exits 3 when there is none.
- `speakers ID [--count N] --json` identifies them: lines of `{"type":"progress","done":<seconds>,"total":<seconds>}`, then `{"type":"done"}` or `{"type":"error","code":…,"detail":…}` with `code` one of `not-set-up`, `no-audio`, `live`, `internal`. SIGTERM cancels it and leaves any earlier result alone.
- `speakers ID --name N --json` reads the name from stdin (empty clears it) and prints the new `speakers.json`. In a terminal, `--name N=NAME` also works.
- `setup speakers` behaves and prints exactly like `setup local`.

## Shell plugin

`Service.qml` (kind `service`) owns the engine Process and all live state. `Window.qml` (kind `panel`) is a `FloatingWindow`. `BarWidget.qml` (kind `bar-widget`). `keepLoaded: true`. `open(payloadJson)` accepts `{"action":"open"|"start"}`; opening an open window focuses it, and never starts a second capture. **The microphone control shows what the engine reports, not what was asked for:** it is off only once the engine has confirmed that. Settings are read again before a start, and the settings in `session.started` win over the ones on screen. Text goes to child processes as separate arguments or stdin, never through a shell string. Keys go only through stdin.

## Ownership while building in parallel

| Worker | Files |
|---|---|
| core | `bin/parley`, `engine/parley/{cli,core,audio,segments,sessions,settings,keys,vad,paths}.py`, `tests/core/` |
| cloud | `engine/parley/{ws,http}.py`, `engine/parley/engines/{openai_live,openai_phrases,google_live}.py`, `tests/cloud/` |
| local | `engine/parley/engines/local.py`, `engine/parley/localsetup.py`, `tests/local/`, `docs/local.md` |
| window | `manifest.json`, `*.qml`, `ui/`, `i18n/`, `tests/ui/` |
| agent | `engine/parley/agent.py`, `docs/agents.md`, `tests/agent/` |
| manager | this file, `engines/base.py`, `README.md`, `INTENT.md`, `tests/run`, `tests/e2e/`, everything else |

Tests use `unittest`, need no key, network or real audio device, and each folder finishes in under a minute. Audio tests run in a private PipeWire instance with its own `XDG_RUNTIME_DIR`, never the machine's own.
