# Local captions

Choose **Local · Whisper Small** in Setup, review the download size and click **Download**. After setup you can transcribe and translate offline without a key or GPU. [Speaker identification](speakers.md) is a separate download.

Allow about 1.3 GB of free space. The download is about 1 GB on Linux x86-64 and aarch64 with standard CPython 3.12–3.14. The ARM worker has run under emulation. Performance on native ARM hardware is unverified.

## Use it from a terminal

Run these from the plugin directory.

```sh
bin/parley setup local --status
bin/parley setup local
bin/parley listen --engine local --mode translate --source auto --target en
```

Status works offline. Setup shows the size and destination before asking for confirmation. If interrupted, run it again. It checks completed files before reusing them. Repeat setup after changing Python minor versions. Use `bin/parley setup local --remove` to remove the runtime and models while keeping sessions.

## What to expect

- Wait for **Listening** while the model loads. Captions arrive at pauses or after about four seconds. If Auto misidentifies a short phrase, choose the spoken language in Setup.
- The worker uses up to four CPU threads at a lower priority and shares them between tracks. If it falls behind, Parley skips older audio and shows a warning. Close heavy applications, turn off the microphone or try transcription alone.
- Quiet speech can be missed. A translation may be blank or inaccurate even when the original looks correct. Check names, dates and amounts with the speaker.

## Models and privacy

[Whisper Small](https://huggingface.co/Systran/faster-whisper-small) (MIT) handles transcription and translation to English using CTranslate2 INT8 and the [Whisper mel filters](https://github.com/openai/whisper) (MIT). For other languages Parley loads [M2M100 418M INT8](https://huggingface.co/jncraton/m2m100_418M-ct2-int8) (MIT) on demand.

Setup fetches [pinned files](../engine/parley/local_artifacts.py) over HTTPS from PyPI’s file host, Hugging Face and GitHub. It verifies byte counts and SHA-256 digests before installation. The private runtime and models live under `parley/runtime/local-v1` and `parley/models/local-v1` in the XDG data directory. The worker uses the system interpreter with site packages disabled. Setup needs no root privileges and installs no system packages.

## Replay the sample call

After setup, install ffmpeg if needed and run the optional test from the repository root. It plays the [synthetic Spanish call](../tests/fixtures/es-phone-call.wav) through the engine at normal speed and reports timing, memory use and any missing phrases. Results depend on CPU load.

```sh
PARLEY_TEST_LOCAL=1 PYTHONPATH=engine python3 -m unittest discover -s tests/local -p test_real.py
```
