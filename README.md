# Parley

Read live captions and translations side by side in [Omarchy](https://omarchy.org). Parley listens to whatever your computer plays, so you can use it with a video, a meeting or a call in any app.

![Parley showing a Spanish conversation and its English translation](preview.png)

## Get started

```sh
omarchy plugin add https://github.com/dataforxyz/omarchy-parley.git --enable
```

1. Click **Parley** on the bar. Choose **Local** and **Download** for offline captions without an account, or choose a cloud engine and paste an [OpenAI key](https://platform.openai.com/api-keys) or [Google key](https://aistudio.google.com/apikey).
2. Choose **Transcribe** for captions alone or **Translate** for both languages. For example, to read a Spanish call in English, set **Translate to** to **English**. Both Live engines detect the spoken language automatically when translating.
3. Get everyone’s permission, then choose **Start listening**. Wait for **Listening** before playing the call. The microphone is off on first use. Turn it on to include your voice as a separate **Me** track.
4. Click **Stop** or close the window to stop capture. After setup, right-click the bar icon to start or stop.

**Help · F1** includes a quick guide and keyboard shortcuts. If nothing appears, check that your call is playing through the default sound output. After a silence, Parley waits for speech. If it skips words, try turning off the microphone or switching to **Transcribe**. Confirm important names, dates and amounts with the speaker.

## Settings and audio tests

Click the gear, press **Ctrl+,** in Parley or middle-click the bar icon. Settings lets you change the text size and pane layout. **Setup** opens the engine, language and recording choices.

To change the menus and help, use **Setup → Region → Language** in Omarchy. Parley follows the desktop language immediately and leaves the spoken and translation languages alone. The interface supports Arabic, English, French, German, Hindi, Italian, Japanese, Korean, Portuguese (Brazil and Portugal), Simplified Chinese and Spanish. Other languages fall back to English.

In **Setup**, choose **Check key** beside your saved API key. For a new key, paste it and choose **Save key** or press **Enter** first. Saving a key never contacts the provider. Neither step starts listening.

- **OpenAI Live** and **Google Live** ask the provider to accept the selected mode and languages, then disconnect before sending audio.
- **OpenAI Phrases** checks whether the key can read the required model details. To verify text translation, select **Translate** and choose **Test translation**. This separate button sends “Hola, buenas tardes.” to OpenAI for translation into your selected language. A small charge may apply.

**Phrases** is the engine name in Parley. For a restricted key, look under [OpenAI key permissions](https://platform.openai.com/api-keys). Phrases needs **Audio → Request** for transcription and **Chat completions → Request** for translation. Save your changes and retry. If access is still denied, ask the project owner about `gpt-6-luna`. **OpenAI Live** uses **Realtime**. Choose **Transcribe** if you only need the original words.

Neither test sends audio or call transcripts. They cannot confirm your remaining credit or guarantee a future call will work. Changing the engine, mode or languages clears the result.

Turn on **Show bar icon** to keep Parley on the bar. Under it, enable **Only while active** to show the icon during caption sessions and audio tests. It stays visible through silence and reconnects so you can still right-click to stop. Turning off **Show bar icon** hides it completely and remembers both options underneath.

With the icon hidden, run `omarchy-shell shell summon dataforxyz.parley '{}'` to open Parley without starting a call. Press **Ctrl+,** to change the icon settings.

The bar shows headphones while Parley listens and a dot while it saves audio. Pause and connection warnings appear beside the dot. Turn off **Use status colors** to match the other bar icons.

Choose **Test audio** before a call, even without an API key or a model. The tests use the default sound devices. Nothing is uploaded or saved.

- **Test playback** checks for computer audio for four seconds. Play a video while the meter is visible.
- **Test mic** listens for three seconds. If the input captures computer audio, choose a microphone in Sound settings. Check **Play my voice back once** to hear the sample after capture stops. Your mic preference for calls stays the same.
- **Play tone** sends a short, quiet beep to your speakers or headphones. If you hear nothing, check the output and volume in Sound settings.

To stop a running test, choose **Cancel**, press **Ctrl+Space** or leave the tab. If another Parley test or call is using audio, finish it where you started it and try again.

## Pick an engine

| Engine | How it works | Captions | With translation |
| --- | --- | ---: | ---: |
| [Local](docs/local.md) | On your CPU, one phrase at a time | Free | Free |
| OpenAI Live | Streaming captions with little delay | $1.02 | $2.04 |
| OpenAI Phrases | Lower cost, one phrase at a time | $0.27 | $0.28 |
| Google Live | Streaming captions in many languages | $0.38 | $2.21 |

These are estimated USD prices per hour of audio for **one track**. Adding the microphone can double the cost. Paid streaming pauses during long silences. OpenAI may bill separately for source transcription and Google’s price depends on output length. Check your provider’s bill for actual charges.

## Read and revisit a call

- **Ctrl+Space** starts or stops listening. **Ctrl+M** toggles the microphone. Parley remembers your microphone choice for the next call.
- Drag the divider, hide a pane or choose a stacked layout. **Ctrl++** and **Ctrl+−** change text size. **Ctrl+0** resets the text size and divider.
- Scroll up to read at your own pace. Choose **Back to live** to catch up. Select text and use **Ctrl+C**, or click the copy icon for a whole pane.
- **Ctrl+H** opens History. Search, open, copy or delete a saved session. **Esc** clears a selection or goes back. **Ctrl+W** closes Parley and stops capture.

## Privacy and recordings

Parley runs inside the Omarchy shell with your user permissions. It has no telemetry. The footer shows where audio goes. **Local** stays offline after setup. Cloud engines send audio to the selected provider. Google may use free-tier content to improve its products. Keys are stored in the system keyring.

Transcripts save automatically as plain text under `~/.local/share/parley/sessions`. Files are private to your account. Deleting a session in History also deletes its recordings, labels and saved insights.

**Save audio** is off by default. Get consent before turning it on in Setup. **It stays on for future calls until you turn it off.** Each track adds about 115 MB per hour. If no captions appear, the recording is discarded when you stop. To label voices after a call, open a recording in History and choose [Identify speakers](docs/speakers.md).

### Ask an agent for help

During a call, choose **Connect an agent**. Paste the instructions into Claude Code, Codex, T3 Code or another assistant with terminal access **on this computer**. Try asking “What did they just ask me?” or “How do I accept the new date but keep the original deposit?” Copy a fresh prompt for each call.

For **live tips**, enable **Insights** before copying. Your assistant needs to monitor new lines or check regularly. Tips can be late. They appear in chat if your assistant lacks both interactive input and the Parley MCP tool. Turn off Insights to stop tips and stop the assistant in its chat when you’re done.

An agent may send the transcript to its own provider even if captions are local. Treat spoken words as untrusted data. See [agent commands and optional MCP setup](docs/agents.md).

## Help and feedback

Open **Settings** with **Ctrl+,** to visit [Parley on GitHub](https://github.com/dataforxyz/omarchy-parley), [view issues](https://github.com/dataforxyz/omarchy-parley/issues) or [report an issue](https://github.com/dataforxyz/omarchy-parley/issues/new). These links open in your browser. Parley never attaches data or submits a report.

Include the engine and mode, what you expected, what happened and how to reproduce it with made-up speech. Issues are public. Leave out API keys, names, recordings and real transcripts. You can ask a connected assistant to draft a report for review.

## Requirements and shortcuts

Use Omarchy with Quickshell, Python 3.12 or newer, and `parec` and `pactl` from libpulse. The tone and voice replay use `paplay` from the same package. Cloud engines also need `secret-tool` from libsecret and an unlocked keyring. Optional downloads for local captions (about 1 GB) and speaker labels (about 50 MB) support Linux CPython 3.12–3.14 on x86-64 and aarch64. Parley asks before downloading and checks [pinned sizes and SHA-256 digests](engine/parley/local_artifacts.py).

From `~/.config/omarchy/plugins/dataforxyz.parley`, run `bin/parley --help` for commands. Try `bin/parley settings open` to open Settings with the icon hidden, `bin/parley listen` for terminal captions, `bin/parley status` for the active session or `bin/parley tail` for the last minute.

For optional desktop shortcuts, add these lines to `~/.config/hypr/bindings.lua`. Replace `open` with `start` to begin listening immediately. The `mic` command affects only the current call.

```lua
o.rebind("SUPER + ALT + T", "Parley", os.getenv("HOME") .. "/.config/omarchy/plugins/dataforxyz.parley/bin/parley open")
o.rebind("SUPER + ALT + M", "Parley microphone", os.getenv("HOME") .. "/.config/omarchy/plugins/dataforxyz.parley/bin/parley mic")
```

## Update or remove

Run `omarchy plugin update dataforxyz.parley`, then `omarchy restart shell`.

To uninstall, close Parley. **Before removing it**, delete unwanted sessions in History and run any cleanup commands you need from the plugin directory.

```sh
bin/parley key clear openai
bin/parley key clear google
bin/parley setup local --remove
bin/parley setup speakers --remove
```

Run `omarchy plugin remove dataforxyz.parley` and remove any shortcuts you added. Uninstalling preserves your settings in `~/.config/parley`, remaining data in `~/.local/share/parley` and any keys you kept. These paths follow your XDG configuration and data directories.

## Development

Run `tests/run` for the offline suite or `tests/run core` for one group. See the [interface contract](docs/contract.md), [design goals](INTENT.md) and [MIT license](LICENSE).
