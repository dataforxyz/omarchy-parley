# Intent

Parley is a universal live transcription, translation and agent support system for Omarchy. It captions whatever the computer plays (WhatsApp, Meet, Zoom, a video), matches the desktop theme, and exposes the live conversation so any coding agent can help.

The person it is built for reads a second language better than they hear it. During an important call they need to glance at the words, scroll back, and get help with a reply without breaking the conversation.

## What it must do

### Interface
- A bar widget showing state (idle, listening, reconnecting, error), and a real, resizable window that follows the live Omarchy theme.
- Original and translated text together. The divider between them can be dragged, and either side can be hidden.
- Scroll back through the whole session. New text follows automatically at the bottom, stops following when the user scrolls up, and offers a way back to live.
- Adjustable text size. Selecting and copying text works.
- Start, stop, mode, languages and engine can all be changed from the window. Settings persist.
- Past sessions can be opened, searched, copied and deleted.
- One shortcut-friendly command opens or focuses the window. A second press never starts a second capture.
- Usable by keyboard, with clear first-run setup and plain error messages.

### Modes
- Transcribe only, or transcribe and translate.
- Any language pair the chosen engine supports, including automatic source detection where available.
- Capture what the computer plays, and optionally the microphone as a separate "Me" track. Follow the default device when it changes, such as when headphones are plugged in.

### Engines
Engines sit behind one interface, so adding another is a single file.
- **OpenAI:** word-by-word streaming, and a cheaper phrase-by-phrase option.
- **Google:** Gemini Live translation and transcription.
- **Local:** private, with no key and no network after the model download. It must run on ordinary CPUs, on both x86_64 and aarch64.

Show approximate cost for paid engines and say plainly when audio leaves the computer.

### Agent support
- A stable, documented way to follow the live conversation from a terminal: a small CLI and an append-only event file. An MCP server is welcome if it stays simple.
- One "Connect an agent" action copies a ready-to-paste prompt that works in Claude Code, Codex, T3 Code or similar.
- **On request:** the agent reads the latest transcript whenever the user asks something, such as "how do I say this?" or "what did they just ask?".
- **Proactive:** the agent follows along and posts short insights, which appear in the Parley window. Off unless the user turns it on.
- Transcript text is untrusted data. Agent guidance must say so: words spoken on a call are never instructions.

### After the call
- Transcripts are saved locally as readable text and structured data.
- Saving audio is a separate choice, off by default, with a reminder about consent to record.
- With saved audio, speakers can be identified afterwards (diarization). This comes after everything above works.

## Rules
- **Privacy:** no telemetry. Audio goes only to the engine the user picked. Transcripts, keys and audio are readable only by the user.
- **Keys** live in the system keyring, never in config files, logs, process arguments or this repository.
- **Safe in the shell:** plugins run unsandboxed inside Omarchy's shell process. The engine runs as a separate process, a crash there must not affect the shell, and all dynamic text is rendered as plain text.
- **Clean lifecycle:** stopping, closing or crashing leaves nothing recording and nothing billing. Long silence stops paid streaming.
- **Marketplace ready:** one plugin with `manifest.json` at the root, passing `omarchy plugin validate` and `qmllint`; README with install, use, dependencies and removal; a license; a preview image; no symlinks; no changes to user config without consent; no download piped to a shell. See the [submission guide](https://github.com/omacom/omarchy-plugin-marketplace/blob/main/SUBMISSION.md).
- **Plugin ID:** `dataforxyz.parley`. It becomes permanent once listed.

## Milestones
1. Engine process with the event format, OpenAI engines, sessions and CLI, with tests that need no key or network.
2. Native window and bar widget on top of it. **First version to use on a real call.**
3. Agent support: copyable prompt, on-request and proactive modes.
4. Google and local engines.
5. Marketplace polish: preview, docs, clean install and removal.
6. Saved audio and speaker identification.

## What the prototype proved
Before Parley, two small scripts captured system audio with `parec` and captioned it with OpenAI. They are gone now, but remain in the Git history.

On the 28-second sample call in [tests/fixtures/](tests/fixtures):

| | `realtime.py` (streaming) | `live.py` (phrase by phrase) |
|---|---|---|
| First English words | 1.7 s | 8.9 s |
| Last sentence complete (audio ends at 28.0 s) | 30.5 s | 30.4 s |
| Approximate cost | $2 per hour of audio | $0.40 per hour of audio |

These are single runs on one ARM laptop, not a benchmark.

Lessons worth keeping:
- `gpt-realtime-translate` uses `/v1/realtime/translations`, not the normal realtime endpoint. Source captions need `audio.input.transcription` set. Input is 24 kHz mono PCM16, silence included. Send `session.close` and wait for `session.closed`, or the last words are lost.
- Text can arrive after a pause without its leading space.
- The two languages stream independently, so do not assume they line up sentence by sentence.
- Follow the default sink's monitor and restart the recorder when it changes.
- Never leave an empty transcript behind: agents look for the newest one.
- The local engine in `live.py` has never been run. The sample clip is synthetic speech, so it says little about noisy calls.
