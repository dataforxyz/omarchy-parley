# Who spoke when

1. Get everyone’s consent. In Setup, turn on **Save audio** before starting a call. Each track uses about 115 MB per hour. Turn it off again for future calls if you only need one recording.
2. Stop listening and open the saved session in **History**. Select **Identify speakers** and confirm the one-time download of about 50 MB.
3. Leave the number of speakers on **Auto**, or enter how many people you hear on computer audio (1–32). Select **Identify**. Click a speaker label to name that person. Clear the field to restore the numbered label.

Analysis runs locally, even if you used a cloud engine for live captions. It requires no key, GPU or [local caption engine](local.md). Your microphone has its own label. People sharing that mic also share a label.

## Accuracy and privacy

Parley groups similar voices within one recording. Short exchanges, overlapping speech, background noise and caption delays can cause mistakes or leave a line unlabeled. Check the labels before relying on them. Native ARM performance is unverified.

Voice embeddings stay in memory. Only timings, labels and names are saved in the session’s private `speakers.json`. Rerunning can change the numbers. Names carry over only when speaking times still match closely. Cancelling leaves previous results intact. Deleting the session removes the recording and labels.

## Terminal commands

From the plugin directory, use `bin/parley sessions list` to find a completed session. Replace `ID` below with its ID.

```sh
bin/parley setup speakers
bin/parley speakers ID
bin/parley speakers ID --name 1
bin/parley speakers ID --show --json
bin/parley speakers ID --count 3
```

Enter a name on stdin when prompted. An empty line clears it. Inline names can enter shell history. The `--show` command exits with status 3 if no result exists.

Setup verifies [pinned sizes and hashes](../engine/parley/local_artifacts.py) and installs into `parley/runtime/speakers-v1` and `parley/models/speakers-v1` in the XDG data directory. Run `bin/parley setup speakers --status` to check offline or `bin/parley setup speakers --remove` to remove the runtime and models. You can still view and rename saved labels.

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
