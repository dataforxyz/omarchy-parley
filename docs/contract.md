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

- The bar widget and window share one service. It runs one engine process per session. Closing the window stops listening. The engine drains and exits on stdin EOF, `stop`, SIGTERM, SIGINT or SIGHUP.
- The core and cloud engines use the Python 3.12+ standard library, `parec` and `pactl` on x86-64 and aarch64. Cloud engines use `secret-tool` for keys. [Local captions](local.md) and [speaker identification](speakers.md) have separate, optional downloads that require consent.

## Files on disk

| Path | Content |
|---|---|
| `$XDG_CONFIG_HOME/parley/settings.json` | settings, written only by `parley settings set` |
| `$XDG_DATA_HOME/parley/sessions/<id>/events.jsonl` | durable events, append-only |
| `$XDG_DATA_HOME/parley/sessions/<id>/transcript.txt` | readable text, appended while live, rewritten in order of speech when the session ends |
| `$XDG_DATA_HOME/parley/sessions/<id>/audio-<track>.wav` | only if saving audio is on, see [Saved audio](#saved-audio-and-speakers) |
| `$XDG_DATA_HOME/parley/sessions/<id>/speakers.json` | only after identifying speakers |
| `$XDG_DATA_HOME/parley/models/`, `.../runtime/` | local caption and speaker models and their runtimes |
| `$XDG_RUNTIME_DIR/parley/engine.lock`, `control.sock` | single instance lock, control socket |

Session directories use mode 0700 and files use 0600. New IDs use local time (`YYYY-MM-DD_HHMMSS`) followed by a hyphen and a random decimal suffix. This distinguishes calls started in the same second even if the first left no files. Earlier IDs with or without a numeric suffix still work. Validate external IDs with [`paths.session_id`](../engine/parley/paths.py) before accessing disk. The first nonempty caption creates the directory. At shutdown Parley discards sessions without a final caption.

## Events

One JSON object per line, UTF-8. Every event has `v` (1), `type` and `t` (Unix seconds, float). A session keeps one clock (`clock.now()`) that includes sleep and ignores corrections of the system clock, so times never run backwards. Readers ignore unknown types and fields. All text is untrusted.

`track` is `them` (computer audio) or `me` (microphone). `side` is `source` or `target`. The streams are independent. Match segments only by an explicit shared `pair`.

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

`start` and `end` estimate speech times within the audio each connection received. `seg` is unique in a session. Segments close at a sentence end, a pause or about 20 seconds. Events and live `follow` output use completion order. Sort a transcript by `start`, then `seg` to recover speech order. Sort sessions by the `t` of `session.started`, then ID.

The UI translates each error `code`. The optional `detail` is for diagnostics. Codes include `no-key`, `bad-key`, `no-credit`, `rate-limited`, `network`, `no-audio-device`, `engine-refused`, `not-set-up`, `unsupported-language`, `already-running` and `internal`. The nonfatal warnings `overloaded` and `missed` flag skipped audio or possible gaps in speech. `audio-not-saved` and `transcript-not-saved` flag disk errors while captions continue.

After a successful transcription, OpenAI Phrases reports `translation-access` if Chat Completions explicitly reports missing permissions and `translation-refused` for other generic refusals. Both keep the original text. Invalid keys, rate limits and exhausted credit retain their own codes. Provider error text stays out of the journal.

## Engine process stdin

Send one JSON command per line. Use `{"cmd":"stop"}` to end the session and `{"cmd":"insight","text":"Check the date"}` to post a tip. An optional `session` on the tip must match the live ID. A mismatch returns `not-running` before posting or saving the tip.

- `{"cmd":"configure","mode":"transcribe"}` changes the mode. `configure` accepts any subset of `engine`, `mode`, `source`, `target`, `mic` and `insights`. Only affected streams restart. Only a provider change restarts capture. The previous connection drains in parallel. Engines ignore `source` outside their `source_modes`.
- Send increasing `request` numbers to track changes. Each `config` reports the last request answered. A refusal emits a nonfatal `error` followed by the active `config`. Captions continue. A newer choice supersedes a pending refusal.
- `{"cmd":"mic","on":false}` stops the microphone immediately, even during a pending change. A `config` event confirms the result. Omit `on` to toggle the last requested value. The reply includes `mic`. Computer audio continues. Insights changes also apply immediately.
- Commands affect the current call only. The window saves its own engine, language, mode and mic-on changes after confirmation. It saves mic-off and Insights immediately.

The control socket accepts the same commands plus `{"cmd":"status"}`. Each connection carries one request and one reply, either `{"ok":true,…}` or `{"ok":false,"code":…}`. Status includes `id`, `state`, `path`, session time `t`, `saving` (false after a failed event write), active `settings`, `usage` and `partials`. The `missed_at` timestamp tracks the latest gap even when repeated warnings are throttled. It is null until a gap occurs.

## Settings

Parley’s bar entry in Omarchy’s `shell.json` stores three booleans. `showIcon` and `statusColors` default to true. `onlyWhileActive` defaults to false. With both visibility switches on, the icon appears from caption startup through shutdown, including pauses and reconnects, and while a local audio test runs. Turning off `showIcon` always hides the icon and keeps the other choices. Only an explicit toggle writes the merged entry through the scoped shell API. Hiding collapses the widget without disabling its service or moving the entry.

The remaining preferences live in Parley's settings file.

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

Writes are atomic and preserve unknown keys. Invalid values fall back to defaults on read. If an existing settings file has no valid engine or cannot be read, `settings.read()` flags the problem and resets `setupDone` to false. `engine` refuses to start and `listen` requires an explicit `--engine`. Save an engine choice to repair the file. This prevents a silent switch to cloud processing.

## Command line

Every read command in `bin/parley` takes `--json`. Exit codes are 0 for success, 1 for failure, 2 for incorrect usage and 3 for no matching session or data. `sessions show --max-bytes N` exits 4 before reading a larger journal. The window uses a 32 MiB limit.

| Command | Purpose |
|---|---|
| `engine` | the engine process |
| `listen [--engine --mode --source --target --mic / --no-mic --device]` | caption in the terminal with optional overrides |
| `stop`, `status` | through the control socket |
| `mic [on / off]` | set or toggle the microphone for this call |
| `open`, `start`, `settings open` | summon the plugin with action `open`, `start` or `settings` and check for `ok` |
| `test-audio {output,mic,speakers} [--playback]` | check the output monitor for 4 seconds, test the mic for 3 seconds or play a quiet tone. Only the mic accepts `--playback` |
| `settings [get [KEY] / set KEY=VALUE…]` | read or update preferences |
| `engines` | every engine's info, languages, key status, cost |
| `key status/set/clear PROVIDER` | keyring under `service=parley account=<provider>`. `set` reads stdin only |
| `key check ENGINE MODE SOURCE TARGET [--test-translation]` | check a cloud key without audio. The optional flag requests a potentially billable sample translation in OpenAI Phrases Translate only |
| `sessions [list/show ID/search TEXT/delete ID…]` | `search -` reads the text from stdin |
| `setup {local,speakers} [--status / --remove]` | check, download or remove optional models. Changes require confirmation unless you pass `--yes` |
| `tail [--seconds N / --lines N] [--live [ID]] [--insights]` | latest transcript, including partials and state when live. Either flag excludes saved sessions |
| `follow [--live ID / --session ID] [--insights]` | follow one call. Only `--session` permits replay. `--live` and `--insights` include live state updates |
| `insight TEXT [--from NAME] [--live ID]` | post a tip, optionally scoped to one call. `insight -` reads one line from stdin |
| `speakers ID [--count N / --show / --name N]` | identify or name the speakers in a saved recording |
| `prompt [--proactive] [--language CODE]` | print the agent prompt with the current live ID when available |
| `mcp` | stdio MCP server |

`cli.py` dispatches commands. `agent.py`, `localsetup.py` and `speakers.py` register theirs with `add_commands(subparsers)`.

For [agent commands](agents.md), `--live ID` requires the specified call to be active. `--insights` stops reads if Insights are disabled and cannot be combined with replay. The MCP `tail` and `insight` tools also accept a `live` ID.

Audio tests share the engine lock. They use no caption engine, key or session files. The mic test rejects a playback monitor before capture. Only explicit replay buffers the mic sample in memory. Capture closes before playback through `paplay`.

With `--json`, one line per event reports `type=progress` with a normalized RMS `level` or `playing=true`, then `type=done` with `result` of `detected`, `quiet` or `played`. Failures emit `type=error` with matching `code` and `result` of `busy` (another test or call), `monitor` (choose a microphone), `unavailable` or `playback-failed`. A successful playback only confirms the stream finished.

## Shapes shared between modules

- Subcommands register with `set_defaults(func=fn)`, where `fn(args) -> int` is the exit code.
- `settings.load() -> dict`; `sessions.events(id)` iterates events; `sessions.list_sessions()` is newest first; `sessions.request(command) -> dict` talks to the control socket and returns `{"ok":false,"code":"not-running"}` when nothing is live.
- `seg` and `pair` are increasing integers. `start` and `end` are Unix seconds, in events and in `Phrase`; engines pass a phrase's times through unchanged.
- `status`: settings in use are under `settings`, `path` is the session directory (null before the first words), `partials` is a list of `partial` events.
- `parley engines --json`: a list of objects with every `EngineInfo` field under its Python name, plus `available` (null or an error code) and `key` (`set`, `missing`, `unavailable`, or null when no key is needed).
- `parley key status/set/clear … --json` returns `{"provider":…,"key":…}`, never the key itself.
- `parley key check … --json` returns `{"type":"done","result":"accepted"}` for a Live session acknowledgement or `{"type":"done","result":"models"}` for Phrases model visibility. With `--test-translation`, Phrases sends the fixed greeting “Hola, buenas tardes.” through the normal translation endpoint instead of looking up models. A nonempty response returns `{"type":"done","result":"translated"}`. Failures return `{"type":"error","code":…}` with a local error code. Checks create no caption sessions or files.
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
- Cloud engines implement `async def check(config)`. Live checks share the session setup used for captions and disconnect on acknowledgement. Phrases retrieves the model details needed by the selected mode. Neither sends audio or text for processing.
- `vad.phrases(audio, rate, max_seconds=7.0, min_silence=0.45, short_silence=None)` yields `Phrase(pcm, start, end)`. Local waits for a longer pause after less than two seconds of speech.
- `ws.py` provides an asyncio WebSocket client with TLS verification, `connect(url, headers)`, `send(str)`, async iteration over text, `close()` and `HandshakeError(status, body)`. `http.py` provides `async def post(...)` with time and size limits.
- Test servers can override the API base with `PARLEY_OPENAI_BASE` or `PARLEY_GOOGLE_BASE` on loopback only.

## Saved audio and speakers

Off by default. With `saveAudio` on, the core also writes what it records, one file per track: `audio-them.wav` and `audio-me.wav`, 16 kHz mono PCM16, 0600. Sample `n` was heard at `start + n / rate`, where `start` is Unix seconds from the `audio` event. Pauses and lost devices are left as holes in the file, so times stay true and silence takes no disk space. The header may be stale after a crash, so readers go by the size of the file. Turning the microphone off ends its recording at once too. `configure` does not take `saveAudio`; it applies from the next session. Deleting a session deletes its audio.

`speakers.json`: `{"v":1,"tracks":{"them":[{"start":…,"end":…,"speaker":1}, …]},"segments":{"<seg>":1},"names":{"1":"Ana"}}`, written atomically, 0600. Times are Unix seconds. `segments` gives the best speaker for each source and target segment of that track, and leaves out the ones that are unclear. Everything runs on this computer.

- `speakers ID --show --json` prints `speakers.json`, or exits 3 when there is none.
- `speakers ID [--count N] --json` identifies them: lines of `{"type":"progress","done":<seconds>,"total":<seconds>}`, then `{"type":"done"}` or `{"type":"error","code":…,"detail":…}` with `code` one of `not-set-up`, `no-audio`, `live`, `internal`. SIGTERM cancels it and leaves any earlier result alone.
- `speakers ID --name N --json` reads the name from stdin (empty clears it) and prints the new `speakers.json`. In a terminal, `--name N=NAME` also works.
- `setup speakers` behaves and prints exactly like `setup local`.

## Shell plugin

`Service.qml` owns the engine process and live state. `Window.qml` is a `FloatingWindow` and `BarWidget.qml` supplies the bar icon. The service stays loaded and idle until requested.

`open(payloadJson)` accepts the actions `open`, `settings` and `start`. Opening Settings starts no audio. Reopening a window focuses it and cannot start a second capture. During captions the microphone control follows the engine's confirmed state. During a microphone test the bar shows the mic until capture ends, including when replay follows.

Parley reads settings again before starting. The settings in `session.started` take precedence over the ones on screen. Child processes receive text through separate arguments or standard input. Keys go only through standard input.

## Testing

`tests/run` uses no provider keys or network. Audio tests use a private PipeWire instance. UI tests run actual Quickshell windows on a private headless display. The [optional local replay](local.md#replay-the-sample-call) uses previously downloaded models.
