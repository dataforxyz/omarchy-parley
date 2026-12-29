# Local captions

Run `bin/parley setup local` and review the size and destinations before confirming.
On stock CPython 3.14 the download is 1,030 MB on x86_64 or 1,001 MB on aarch64.
Allow about 1.3 GB of free space. The ordinary Linux builds of CPython 3.12–3.14
are supported. No key, GPU, uv, pip, sudo or system package changes are needed.

- `bin/parley setup local --status` prints JSON without contacting a server.
- `bin/parley setup local --yes --json` confirms up front and prints progress as JSON lines.
- `bin/parley listen --engine local --source auto --target en` starts a session.
- `bin/parley setup local --remove` removes the private runtime and models. It leaves sessions alone.

[Identifying speakers in saved recordings](speakers.md) is a separate, optional
download. Either feature can be installed and removed independently.

Setup uses HTTPS to PyPI's file host, Hugging Face and GitHub. The
[lock list](../engine/parley/local_artifacts.py) pins exact wheels, model revisions,
byte counts and SHA-256 digests. Rerun setup after interruption or a Python minor
version change. Completed downloads are checked before reuse. Files live under
`parley/runtime/local-v1` and `parley/models/local-v1` in the XDG data directory.
Only setup downloads anything. The isolated child uses the stock interpreter
with site packages disabled and imports the private wheels directly.

## What runs

[Whisper Small](https://huggingface.co/Systran/faster-whisper-small) (MIT, 484 MB)
runs as INT8 on CTranslate2. For English translation it decodes the same audio
features a second time. For other targets it translates the transcript with
[M2M100 418M INT8](https://huggingface.co/jncraton/m2m100_418M-ct2-int8)
(MIT, 496 MB, loaded on demand). Together they peaked at about
870 MiB in a separate translation trial. A standalone Spanish-to-French check
gave “Bonjour, bon après-midi” for “Hola, buenas tardes.” The 83 spoken languages
have tokens in both vocabularies. There are 99 target codes. When languages
match, Parley copies the transcript. Set the source manually if short phrases
confuse automatic detection.

One child serves both tracks across pauses and configuration changes. It runs at
lower priority with at most four inference threads. It ends on session close,
engine switch or parent death. Each track waits for a pause of 280 ms or cuts at
4.2 seconds. Beyond two waiting phrases it drops the oldest and reports
`overloaded`. A failed translation keeps the transcript and reports `missed`.
The same warning covers uncertain speech and interrupted processing.
Energy, noise, no-speech and confidence checks can suppress quiet words as well
as false captions. Check important names, dates and amounts against the speaker.

## Why this runtime

All three options had CPython 3.14 wheels for both Linux architectures. These are
single x86_64 spot checks on the same 3.06 seconds of Spanish (3.12–6.18 in the
fixture), fixed language, four threads, transcription only. Time excludes model
loading. Different models, quantization and decoders make these examples of
candidate configurations, not a general speed ranking.

| CPU configuration | Model download | Decode | Peak RSS | Heard for “revisando” |
| --- | ---: | ---: | ---: | --- |
| [pywhispercpp 1.5.3](https://pypi.org/project/pywhispercpp/1.5.3/), Whisper Base Q5_1, 300 encoder frames | 60 MB | 0.41 s | 147 MiB | realizando |
| [sherpa-onnx 2.0.4](https://pypi.org/project/sherpa-onnx/2.0.4/), Whisper Base INT8 | 161 MB | 0.71 s | 331 MiB | redizando |
| [CTranslate2 4.9.5](https://pypi.org/project/ctranslate2/4.9.5/), Whisper Small INT8 | 484 MB | 0.67 s | 596 MiB | revisando |

The smaller Whisper models also use the MIT weights. CTranslate2 exposes
Whisper's encoder and translation directly. Using it with NumPy and the
[original mel filters](https://github.com/openai/whisper) avoids the full
faster-whisper dependency tree. Voxtype is optional and may have a different
model or provider configured. A single [OPUS language pair](https://huggingface.co/Helsinki-NLP/opus-mt-en-es)
(Apache-2.0) covers fewer directions. [NLLB-200 distilled](https://huggingface.co/facebook/nllb-200-distilled-600M)
is restricted to noncommercial use (CC BY-NC 4.0).

### ARM evidence and limits

The following aarch64 wheels were downloaded and verified. The same model files
serve both architectures. Under QEMU user emulation the isolated 3.14 worker
recognized Spanish and returned “Hello, good afternoon. How are you?” for the
opening 2.95 seconds. **Native aarch64 latency, memory use and reliability remain
unproven.** Other Python minor versions were resolved from PyPI metadata only.

```
ctranslate2-4.9.5-cp314-cp314-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl
numpy-2.6.0-cp314-cp314-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl
pyyaml-6.0.5-cp314-cp314-manylinux2014_aarch64.manylinux_2_17_aarch64.manylinux_2_28_aarch64.whl
sentencepiece-0.2.3-cp314-cp314-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl
```

## Replay

To reproduce after setup, run the optional test from the repository root with
ffmpeg installed. The ordinary `tests/run local` suite uses no model or network.

```sh
PARLEY_TEST_LOCAL=1 PYTHONPATH=engine python3 -m unittest discover -s tests/local -p test_real.py
```

One real-time replay of [the synthetic call](../tests/fixtures/es-phone-call.wav)
on a Ryzen 5 PRO 5650U, four inference threads, automatic source, English target.
One-minute load went from 3.37 to 3.65 on 12 logical CPUs. Ten-second memory
pressure was zero at both checks. This says little about noisy live calls.

The model was ready at 1.27 s. Both languages first appeared at **2.55 s**.
The last phrase arrived at 28.61 s for 27.90 s of audio. Sum of worker request
times divided by audio duration was **0.293**. Peak child RSS was **596 MiB**.
Median delay from the detector's phrase end to delivery was **0.84 s**. The
second translation failed the confidence check and “anticipo” was mistranslated.
The columns below preserve the actual output.

| End (s) | Delay (s) | Source | English |
| ---: | ---: | --- | --- |
| 1.76 | 0.79 | Hola, buenas tardes. | Hello, good afternoon. |
| 2.80 | 0.89 | Como le va. | — |
| 6.18 | 0.83 | Mire, le hablo porque estuvimos revisando el contrato. | Look, I'm talking to you because we were checking the contract. |
| 9.06 | 0.84 | y hay un par de cosas que me gustaría platicar con usted. | and there are a couple of things that I would like to talk to you about. |
| 11.56 | 0.64 | La primera es la fecha de entrega. | The first is the delivery date. |
| 14.42 | 1.03 | Nosotros la teníamos para el 15 de enero. | We had it for January 15th. |
| 18.00 | 1.33 | Pero la verdad es que con las fiestas, no creo que alcancemos. | But the truth is that with the parties, I don't think we can achieve it. |
| 20.54 | 1.00 | Como ves y la movemos al 22. | As you can see if we move it to 22. |
| 22.66 | 0.93 | y el otro es el anticipo. | and the other is the anticyp. |
| 25.24 | 0.77 | Habíamos quedado en 30%. | We had remained at 30% |
| 27.90 | 0.70 | Pero mi socio dice que prefiere el 40. | but my partner says he prefers 40. |
