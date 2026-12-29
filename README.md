# Parley

Live captions and translation for anything your computer plays, in a native [Omarchy](https://omarchy.org) window. Bring your own AI agent to the conversation.

![Parley captioning a call in Spanish and English](preview.png)

- **Read along live** with calls, meetings and videos, in the original language, your own, or both. Scroll back at any time, and drag the divider to give either language more room.
- **Choose where it runs:** with your own OpenAI or Google key, or privately on your own processor.
- **Point an agent at it.** Claude Code, Codex, T3 Code or any other agent with a terminal can follow the conversation and help you reply.

## Install

```sh
omarchy plugin add https://github.com/dataforxyz/omarchy-parley.git --enable
```

Omarchy asks where to put the bar button. Click it to open Parley, or right-click to start or stop captions. The first time, Parley asks for an engine, a key if the engine needs one, and your languages.

### Requirements

Omarchy already includes everything the cloud engines need: Python 3.12 or newer, `parec` and `pactl` (libpulse), `secret-tool` (libsecret) with an unlocked keyring, and `wl-copy` (wl-clipboard). There are no Python packages to install.

Two extras are optional downloads: the [local engine](docs/local.md) (about 1 GB) and [telling speakers apart](docs/speakers.md) (about 50 MB). Parley shows the size and asks before fetching either.

## Use

Press **Start listening** and play something. Parley captions whatever your computer plays and follows along when you plug in headphones. Turn on the microphone button to add your own words as a separate **Me** track.

Closing the window stops captions. Press <kbd>F1</kbd> in the window for every shortcut.

| Keys | Action |
| --- | --- |
| <kbd>Ctrl</kbd>+<kbd>Space</kbd> | Start or stop |
| <kbd>Ctrl</kbd>+<kbd>M</kbd> | Microphone on or off |
| <kbd>Ctrl</kbd>+<kbd>H</kbd> | Past sessions |
| <kbd>Ctrl</kbd>+<kbd>+</kbd> / <kbd>−</kbd> | Text size |

### Engines

| Engine | Good for | About, per hour of audio |
| --- | --- | --- |
| **OpenAI Live** | Word by word, with the shortest delay | $1.02 captions, $2.04 with translation |
| **OpenAI Phrases** | Lower cost, a phrase at a time | $0.27 captions, $0.28 with translation |
| **Google Live** | Word by word, with many languages | $0.38 captions, $2.21 with translation |
| **Local** | Private and offline after the download, a phrase at a time | Free |

If you know which language they will speak, choose it instead of **Auto**. It matters most for captions without translation, where OpenAI Live can take a very short phrase for another language.

Prices are estimates for one track. The microphone is a second track, so it can double the cost. Long silences pause the paid engines. Your provider's bill is the final word.

### Open it with a shortcut

Parley never edits your settings. To open or focus it with <kbd>Super</kbd>+<kbd>Alt</kbd>+<kbd>T</kbd>, add this to `~/.config/hypr/bindings.lua`:

```lua
o.rebind("SUPER + ALT + T", "Parley", os.getenv("HOME") .. "/.config/omarchy/plugins/dataforxyz.parley/bin/parley open")
```

Use `parley start` instead of `parley open` to begin captions right away. Pressing it again never starts a second capture.

To turn your microphone on or off during a call, whichever window you are in, add a second shortcut:

```lua
o.rebind("SUPER + ALT + M", "Parley microphone", os.getenv("HOME") .. "/.config/omarchy/plugins/dataforxyz.parley/bin/parley mic")
```

The bar shows a microphone while yours is included. This shortcut changes the current call only. The microphone button in the window also sets what the next call starts with.

### Terminal

Run these from `~/.config/omarchy/plugins/dataforxyz.parley`, or use the full path.

```sh
bin/parley status              # what is running now
bin/parley mic                 # microphone on or off during a call
bin/parley listen              # captions in the terminal, without the window
bin/parley tail                # the last minute of the conversation
bin/parley sessions list       # past sessions
bin/parley key set openai      # reads the key from standard input
```

## Get help from an agent

Choose **Connect an agent** in the window and paste the copied prompt into your agent. Then ask it things like "What did they just ask?" or "How do I say we can deliver by Friday?"

Turn on **Insights** if you also want the agent to post short tips in the window as people talk. This is off by default. See [help during a call](docs/agents.md) for the commands, the event file and the optional MCP server.

## Save audio and tell speakers apart

Turn on **Save audio** in Setup to keep a recording with the transcript, from the next session on. It is off by default and takes about 115 MB an hour for each track. Get everyone's consent first.

Open that session in History afterwards and choose **Identify speakers**. Parley labels who said what, and you can give each speaker a name. This runs on your computer and needs a one-time download of about 50 MB. See [who spoke when](docs/speakers.md).

## Privacy

- Audio goes only to the engine you pick. The window always says whether it leaves your computer. There is no telemetry.
- Google may use what you send on its free tier to improve its products. Use a paid key for private conversations.
- Keys are kept in your system keyring.
- Transcripts are saved in `~/.local/share/parley/sessions`, readable only by you. You can delete them from the window. Audio is saved only if you turn that on, in the same place.
- An agent you connect may send what it reads to its own provider, even when captions run locally.
- Tell the people you are talking to. Some places require their consent to transcribe or record.

## Update or remove

```sh
omarchy plugin update dataforxyz.parley
```

Restart the shell with `omarchy restart shell` after an update.

To remove Parley, first clear what it stored, if you want that gone too:

```sh
cd ~/.config/omarchy/plugins/dataforxyz.parley
bin/parley key clear openai
bin/parley key clear google
bin/parley setup local --remove
bin/parley setup speakers --remove
```

Then remove the plugin and any shortcut you added:

```sh
omarchy plugin remove dataforxyz.parley
```

Your transcripts and recordings stay in `~/.local/share/parley` and your settings in `~/.config/parley`. Delete those folders if you no longer want them.

## Development

`tests/run` runs every test with no key and no network. `tests/run core` runs one folder. The [contract](docs/contract.md) describes how the parts fit together, and [INTENT.md](INTENT.md) what Parley is for.

## License

[MIT](LICENSE)
