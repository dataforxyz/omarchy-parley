"""Locked Linux wheels and model files. All sizes in bytes, digests SHA-256."""

import platform
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class File:
    name: str
    url: str
    size: int
    sha256: str


# PyPI release metadata, ordinary (GIL) CPython builds, manylinux.
# Each row is size, SHA-256 and the path under files.pythonhosted.org/packages.
_WHEELS = {
    ("cp312", "aarch64"): (
        (2302170, "9227d7b2d0a151cab2d5d2cce37f1af81808d56633cdf2086a568965bb3476c4",
         "6a/5b/3b172dfe654a23beb11d1233a20eaefb4327409dab2a37a4d78ce54cf1e4/"
         "ctranslate2-4.9.5-cp312-cp312-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
        (15933251, "15da4b65ce6dec765761d0c82586a3af717ea968b87b7bc7c1e86652245508e4",
         "0f/e9/208f0dc480b260bab2fd73c3f925a7a500f5b872b4852157eab50df5555e/"
         "numpy-2.6.0-cp312-cp312-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
        (815143, "aabd838ca752102019b47c6306198daae637831f1baa181ffbeb6d4f14ac612d",
         "6d/43/ac844358abf2146e2a1d89981af725d447dcce9a4dcd28e817a9f0c0c403/"
         "pyyaml-6.0.5-cp312-cp312-manylinux2014_aarch64.manylinux_2_17_aarch64.manylinux_2_28_aarch64.whl"),
        (1627109, "a6b735a8027b998c163e540fdde66ac0bb95fc471f6f4165c8df35fb45385116",
         "31/26/fb6572cc96090953051089f8e4260a455b6b0c7378bb06fb87725224ce61/"
         "sentencepiece-0.2.3-cp312-cp312-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
    ),
    ("cp312", "x86_64"): (
        (30676155, "4eb1a7495b500eb450e24221ca7b63dfc84a37c7591f325e548ea798e7d8f90c",
         "dc/3d/e53966804a80eabbea9de95b4e2b374be798ee1150860d0c12e089446e1a/"
         "ctranslate2-4.9.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
        (16399483, "9c1737987e8ec612b39a357447e3a6a4d5dbb385b05aa234ea913b2dacd3ecf4",
         "5d/fe/d2987a3ed1ea262dd5aeaea3d2cfd3a9901d1abbb77b27ee024ce7135dd6/"
         "numpy-2.6.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
        (848765, "16aa9de7f6e3f71936a4bd131b00fe968a35c5964ae7a2af6395c69686860426",
         "04/ab/fceba584a2f90d2a598200c932c94f1c2ce6f01290a0b0a4971097e46004/"
         "pyyaml-6.0.5-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"),
        (1716727, "cc3189b79c1ffda767f71b04238c27ac746f3b7abc263eab9a41c4cf46aee49e",
         "51/72/42952e5b9f254aa2952c04360b38ed614ca4f5600ee2b0cf8e1c0f6661c5/"
         "sentencepiece-0.2.3-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
    ),
    ("cp313", "aarch64"): (
        (2303458, "4b6d16159152585d6468143eebe422866bbcebc50ddd891c3af387f18b816532",
         "cc/a8/1c6cbb77329ad055670a658c9dfa51a86ece59cc9508d9eb427619ffe73e/"
         "ctranslate2-4.9.5-cp313-cp313-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
        (15925951, "aa39e36e7ec84a8b2d4a2d0abe2ef8ce8cf8f48ce9001109abc7dbe15f403563",
         "62/95/69b4fa4c4ff668252e0316d0153f0408f6a19f9cac2a23f0c7e2f0880638/"
         "numpy-2.6.0-cp313-cp313-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
        (805466, "3979ce0c178aac8e75a6b4f03df9a6fe9d1f0a69b641b820c096ac0c19d96a36",
         "d5/a1/945b4de33a198bd0321931e9ef9dc218ca67c384cc6033f11aad5ed4c9c1/"
         "pyyaml-6.0.5-cp313-cp313-manylinux2014_aarch64.manylinux_2_17_aarch64.manylinux_2_28_aarch64.whl"),
        (1627113, "dfc31f9f133a2712d396efa94d666c2ad83d5611ce34f11339429c6831253014",
         "bb/31/a06474a3e0dc8366873fd10b7bbf690b9ad9b00603e02e5f14a370c74ed3/"
         "sentencepiece-0.2.3-cp313-cp313-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
    ),
    ("cp313", "x86_64"): (
        (30676766, "7188bb3fee9543912b04bcbd2c7bc09936d761c3a14560bd658f6f435b01a81d",
         "a7/6c/863001af0b596adfa538a50fcf3adacb8c7967b3593ddf88afeffe082ea0/"
         "ctranslate2-4.9.5-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
        (16393354, "f70aa880e06c55d07ad9b0575a524204309cbe16e19daf37c15e064e397f4e78",
         "d5/7c/4ffcbb7484c0cfb386841ae4d40a63d3ac9dfd07c75f5ca3be5015306bcd/"
         "numpy-2.6.0-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
        (839453, "7ff4001d34d9ff63ad938638843db68848258d6c7f5d3590b2fd95ace847002e",
         "6d/02/123fb71a562339d0d384f474ebd0020cf4abb4520716ba5e68b52aa69a43/"
         "pyyaml-6.0.5-cp313-cp313-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"),
        (1717008, "4d82f2a0f704f5d0cf027bc8cc5ad49e23c11a9cc0b5bd08ca51985917963bf5",
         "8f/7e/78634050dcac5c3a6aedd6c315b83ce6bd466ccebf68f31a57d8d5655900/"
         "sentencepiece-0.2.3-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
    ),
    ("cp314", "aarch64"): (
        (2306404, "884bdd3416079584f1ba9b94ace4016d5b0d5627a1ca9adc50c0c6dcd57ac234",
         "43/06/e883620ca6c04b14579464ac3b142e85534c31314ed8243e69afa0959303/"
         "ctranslate2-4.9.5-cp314-cp314-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
        (15948916, "06173679c7845830b4839f495f556175244b839af30ef1d73b7adce69b48fb0c",
         "42/a6/796f0f194a4d275c8044ea3e9002677395d441a7853a98d64c752e549046/"
         "numpy-2.6.0-cp314-cp314-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
        (805128, "e89399a0b45571b040cc90c71e88749f99681a15f04e42b74a59181bfbbcd9aa",
         "fb/c4/1205d26f7e002cbdfd8ab982fad74c3bc662000e0328d02594f8b93ef33a/"
         "pyyaml-6.0.5-cp314-cp314-manylinux2014_aarch64.manylinux_2_17_aarch64.manylinux_2_28_aarch64.whl"),
        (1627519, "9f77802993eb51a08e856278f73894615b9a6cc3244857fcf962bc657578f591",
         "6b/79/918626ea30fe00370ae34ed297189d5572a7b190019ee565074ad2d249d5/"
         "sentencepiece-0.2.3-cp314-cp314-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl"),
    ),
    ("cp314", "x86_64"): (
        (30678103, "2640e70e1999e0e15d8565f34e597c19533c2ebe29cef8da503058d548702caf",
         "c6/92/0bc846ceaafc9e15df67ae0ada65cbb58ef8d1497a6d2de5105f09f3cf2e/"
         "ctranslate2-4.9.5-cp314-cp314-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
        (16397222, "36bd76d5de4638a9e9557e867de74853b309235e7fb4861a41ad8cc88b8c800a",
         "00/45/c3eb639d9725fac8b7c9a3b349e654f3f7929b36e0d224337a8bd3c75373/"
         "numpy-2.6.0-cp314-cp314-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
        (820452, "33a42822785818bfb7622680a044ac602ff6552c4fd42b126d6ffeee0829e041",
         "6c/03/9f47ac82e023f7ef6f9372acb80e7213f8b3493769530bd09ec0dba1b2ac/"
         "pyyaml-6.0.5-cp314-cp314-manylinux2014_x86_64.manylinux_2_17_x86_64.manylinux_2_28_x86_64.whl"),
        (1716877, "22dce81a65b8a1819eef9fef4970d6581ea0cbde7f58fbbbb42521535eba15e2",
         "ad/b3/4269e1c4494b9a17ed6d11a072b3ae52786eac9084bb5c18cdfa9434b5a5/"
         "sentencepiece-0.2.3-cp314-cp314-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl"),
    ),
}


def wheels():
    tag = "cp%d%d" % sys.version_info[:2]
    if getattr(sys, "abiflags", ""):
        return ()
    return _files(_WHEELS.get((tag, platform.machine()), ()))


def _files(rows):
    return tuple(File(path.rsplit("/", 1)[1], "https://files.pythonhosted.org/packages/" + path,
                      size, digest)
                 for size, digest, path in rows)


_WHISPER = ("https://huggingface.co/Systran/faster-whisper-small/resolve/"
            "536b0662742c02347bc0e980a01041f333bce120/")
_M2M = ("https://huggingface.co/jncraton/m2m100_418M-ct2-int8/resolve/"
        "7c1b2620a4e58dacecbd8bf89cfd6da7eb9eb7b0/")
MODELS = (
    File("small/config.json", _WHISPER + "config.json", 2370,
         "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
    File("small/model.bin", _WHISPER + "model.bin", 483546902,
         "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
    File("small/vocabulary.txt", _WHISPER + "vocabulary.txt", 459861,
         "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    File("mt/config.json", _M2M + "config.json", 189,
         "4244772990e30069563e3ddfb4ad6dc95bdfd2ac3de667ea8858c9b0a8433fa8"),
    File("mt/model.bin", _M2M + "model.bin", 490667713,
         "d6703dd9f920ff896e45c3d97b490761bed5944937b90bbe6a7245f5652542d4"),
    File("mt/shared_vocabulary.json", _M2M + "shared_vocabulary.json", 2796509,
         "7eb5d0ff184c6095c7c10f9911c0aea492250abd12854f9c3d787c64b1c6397e"),
    File("mt/sentencepiece.bpe.model", _M2M + "sentencepiece.bpe.model", 2423393,
         "d8f7c76ed2a5e0822be39f0a4f95a55eb19c78f4593ce609e2edbc2aea4d380a"),
    File("small/mel_filters.npz", "https://raw.githubusercontent.com/openai/whisper/"
         "86098128c0b4f24f0e2aa2994de830614b474227/whisper/assets/mel_filters.npz", 4271,
         "7450ae70723a5ef9d341e3cee628c7cb0177f36ce42c44b7ed2bf3325f0f6d4c"),
)


# sherpa-onnx 2.0.4 has one Python extension and an ABI-independent core wheel.
_SPEAKER_CORE = {
    "x86_64": (11797675, "085a997fd0d12f1b0dcc98c72dfeed8127be31d88399fb28122c524cb4585698",
        "eb/49/72fc824414b42d3f0729f9b6ed7f43c1c506b085b0f927f6217ebcbe6c02/"
        "sherpa_onnx_core-2.0.4-py3-none-manylinux2014_x86_64.whl"),
    "aarch64": (14456127, "a3660eb06de68740740877fc9362ef871f2ea37f9bc4b9daf1b6309f5ede54a0",
        "5a/70/2f2e7e829a55e445dd63ab1833e4fdb7853f22eb35d165dff7175356ffec/"
        "sherpa_onnx_core-2.0.4-py3-none-manylinux2014_aarch64.whl"),
}
_SPEAKER_PYTHON = {
    ("cp312", "x86_64"): (5154874, "7b36dccf08068325026bd5424213c531620a2439b0e3486d8846e21a024d7210",
        "43/73/eb35466015d61ef29a1e6f5c10fdc7ebf151108101e58e9082a5243d8f2c/"
        "sherpa_onnx-2.0.4-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"),
    ("cp312", "aarch64"): (4901162, "8ec2a24f41c9a7d2f0d46ceb063d2d79e001bd395b1268f748b47f3bafa1589a",
        "82/a6/d17b2b4eb2ba6dfdd9c085147488366b7f32f746bbec06136d5d4dc84c6d/"
        "sherpa_onnx-2.0.4-cp312-cp312-manylinux2014_aarch64.manylinux_2_17_aarch64.whl"),
    ("cp313", "x86_64"): (5155286, "95bdde099e4dceb73d8579ee4a3840d0493522434345b80408f12cd1e2137079",
        "6a/ca/f4ddeaa7ac802ff2097fa5535149ece68765334f6dc707d8e6373fe7a36e/"
        "sherpa_onnx-2.0.4-cp313-cp313-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"),
    ("cp313", "aarch64"): (4901122, "e6d37cbc0c68f944e22dd920b26dcabf7a83c395ed05d99165c06ab8c1fc83e8",
        "1d/98/85fec18177d519e7a78f5dfea45455334785c65a99017c4231559c0aaac4/"
        "sherpa_onnx-2.0.4-cp313-cp313-manylinux2014_aarch64.manylinux_2_17_aarch64.whl"),
    ("cp314", "x86_64"): (5160487, "2995513aec4686ff2f47b50550a08455120543bf7093abdf69c0dc2aa13da901",
        "d1/44/58b27ae47779c51bc4a4b530f8cfa4971dced655ebd5457fb15d9ec00df7/"
        "sherpa_onnx-2.0.4-cp314-cp314-manylinux2014_x86_64.manylinux_2_17_x86_64.whl"),
    ("cp314", "aarch64"): (4904983, "4b624339ed3d98a72b76625d4dfde0743b191812e581227bbafb3301e6afad2a",
        "3b/17/1c59e757a2362b853b1fd1e320b46d164e0ba636feb59476b08c561d7993/"
        "sherpa_onnx-2.0.4-cp314-cp314-manylinux2014_aarch64.manylinux_2_17_aarch64.whl"),
}


def speaker_wheels():
    tag = "cp%d%d" % sys.version_info[:2]
    arch = platform.machine()
    if sys.abiflags or (tag, arch) not in _SPEAKER_PYTHON:
        return ()
    return _files((_SPEAKER_CORE[arch], _SPEAKER_PYTHON[tag, arch]))


_SEGMENTATION = ("https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/"
                 "resolve/9403a6902bb58e3d5ae8c7e77c3422de279db2e0/")
SPEAKER_MODELS = (
    File("segmentation.onnx", _SEGMENTATION + "model.onnx", 5992913,
         "220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079"),
    File("LICENSE", _SEGMENTATION + "LICENSE", 1061,
         "14d7016ad68e7394d6e6b78d96cc2ae431c905287b89674cfdf021e79e62b8ba"),
    # WeSpeaker ResNet34-LM, CC BY 4.0. See docs/speakers.md for attribution.
    File("speaker.onnx", "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
         "speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx", 26530589,
         "ce2c5db3fb2c438f1d58de35577c951bc27ea0d41ef74968de4a480a1a59e39b"),
)
