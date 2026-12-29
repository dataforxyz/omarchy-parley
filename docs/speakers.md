# Who spoke when

Get everyone's consent before recording. Audio saving is off by default.
`bin/parley settings set saveAudio=true` enables it from the next session.
Each recorded track uses about 115 MB per hour of audio. Change the setting
back to `false` to stop saving future calls. Deleting a session also deletes
its recordings and speaker labels.

Speaker analysis runs on this computer, after the call. It needs no key, GPU or
[local caption engine](local.md). The live caption engine you choose still
determines whether call audio goes to a provider.

## Use it

Run `bin/parley setup speakers` once. On Linux CPython 3.14 the download is
49.5 MB on x86_64 or 51.9 MB on aarch64. Installed size was about 81 MiB on
x86_64. Setup checks [pinned sizes and SHA-256 hashes](../engine/parley/local_artifacts.py)
and reuses verified downloads if you rerun it. Use `--status` for offline JSON
status or `--remove` to remove just this runtime and its models. Both live in
their own `speakers-v1` directories under Parley's XDG data directory.

Use `bin/parley sessions list` to find a completed session and replace `ID` below.

```sh
bin/parley speakers ID
bin/parley speakers ID --name 1
bin/parley speakers ID --show --json
bin/parley speakers ID --count 3
```

- The first command finds speakers automatically and prints their turns.
  Enter a name on stdin for the second command, or an empty line to clear it.
  Inline names such as `--name 1=Host` also work and may enter shell history.
- `--show` reads the saved result and exits 3 if there is none. Viewing and
  renaming work even after removing the models.
- Use `--count N` when you know the number of people on computer audio (1–32).
  The microphone gets one separate number since it normally belongs to the
  caller. People sharing that mic will share a label. Speaker numbers can
  change on rerun. Names carry over only when old and new speaking times
  match closely in both directions on the same track.

The session's private `speakers.json` holds turns, segment assignments and
names. Voice embeddings stay in memory and disappear when analysis ends.
Cancellation and errors leave the previous result intact. A WAV header that
understates the length after a crash is recoverable. Missing files, invalid
formats, partial samples and lengths beyond the file end stop analysis.
Damage to valid-looking samples may go undetected.

## How labels are assigned

A low-priority worker runs one inference thread. It reads eight-second windows
with up to a second of context on each side. It skips sparse gaps where the
filesystem reports them and splits turns at digital silence of 300 ms or more.
It groups similar voices by comparing each turn to up to 32 running averages.
Only timing and label metadata grow with the call.

Phrase captions use speech times directly. For streaming captions, Parley fits
a delay of 0.2–6 seconds to speech and pause boundaries, separately for each
engine, track and side of the translation. A speaker must dominate the
interval and agree across plausible delays with timing jitter. Unclear
segments stay unlabeled. Rapid exchanges, variable network delays, similar
voices and noisy or overlapping speech can still cause mistakes.

## Measurement

We mixed 13 turns by three readers from [LibriSpeech dev-clean](https://www.openslr.org/12/)
(CC BY 4.0) into a 41.3-second call, including three 0.8-second turns and
2.6 seconds of two voices together. This was also the development sample.
The reference used clip boundaries, including natural pauses. We scored
10 ms frames including overlaps, with no boundary tolerance, after the best
one-to-one speaker mapping.

| Run | Wall time | Peak child RSS | Diarization error | Exact voices on short turns | Exact voices in overlap |
| --- | ---: | ---: | ---: | ---: | ---: |
| Automatic, found 3 | 3.20 s | 179 MiB | 4.27% | 94.17% | 91.15% |
| `--count 3` | 3.07 s | 189 MiB | 4.27% | 94.17% | 91.15% |
| Automatic, call at end of a 3-hour sparse WAV | 3.03 s | 181 MiB | 4.40% | 90.83% | 92.31% |

The first run missed 1.35 seconds, added 0.04 and confused 0.25 out of
38.40 reference speaker-seconds. Simulated captions arrived 1.7 seconds
late for source and 3.1 seconds late for target, with ±0.12 seconds of
jitter. All runs assigned 20 of 26 correctly and left six unlabeled.
Actual provider timing and three hours of continuous speech remain untested.

The test CPU was a Ryzen 5 PRO 5650U. One-minute load went from 2.26 to 2.06
with zero ten-second CPU and memory pressure at both checks. All Linux wheels
for stock CPython 3.12–3.14 were downloaded and hash-checked for both
architectures. Under aarch64 emulation CPython 3.14 loaded the runtime but
an eight-second inference exceeded 100 seconds. **Native ARM performance and
accuracy remain unverified.**

## Models and licenses

- [sherpa-onnx 2.0.4](https://pypi.org/project/sherpa-onnx/2.0.4/) and its
  core wheel use Apache-2.0 and include ONNX Runtime (MIT).
- [pyannote segmentation 3.0, sherpa ONNX conversion](https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/tree/9403a6902bb58e3d5ae8c7e77c3422de279db2e0)
  is MIT, © 2022 CNRS. Setup also installs its license.
- The WeSpeaker project's [VoxCeleb ResNet34-LM](https://huggingface.co/wespeaker/wespeaker-voxceleb-resnet34-LM/tree/f0c48c298fd835726c27956a5d617bad7115627e)
  is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
  The [sherpa release](https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx)
  adds 280 bytes of ONNX metadata to the original file. The original bytes
  match throughout. Parley uses that release unchanged.
