"""LongCat-Video-Avatar 1.6: load once, loop over the shots.

The pinned script loads every model inside generate(). Here its loaders are wrapped so the first shot loads them and
later shots get the same objects; the script itself is not edited."""
import json
import math
import shutil
import sys
import wave
from pathlib import Path

items, weights, w, h, mib = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]), *map(int, sys.argv[3:6])
import torch.distributed as dist  # noqa: E402

import run_demo_avatar_single_audio_to_video as lc  # noqa: E402

cache: dict = {}


def once(fn, key):
    def f(*a, **k):
        if key not in cache:
            cache[key] = fn(*a, **k)
        return cache[key]
    return f


class Loader:
    """Stands in for a model class: from_pretrained loads once, everything else passes through."""

    def __init__(self, cls):
        self._cls, self.from_pretrained = cls, once(cls.from_pretrained, cls.__name__)

    def __call__(self, *a, **k):
        return self._cls(*a, **k)

    def __getattr__(self, n):
        return getattr(self._cls, n)


def dit_once(*a, **k):
    if "dit" not in cache:
        cache["dit"] = d = load_dit(*a, **k)
        seen = set()
        real = d.load_lora

        def lora(path, name, **kw):                       # adding the same LoRA twice would double its effect
            if name not in seen:
                seen.add(name)
                return real(path, name, **kw)
        d.load_lora = lora
    return cache["dit"]


for n in ("AutoTokenizer", "UMT5EncoderModel", "AutoencoderKLWan", "FlowMatchEulerDiscreteScheduler"):
    setattr(lc, n, Loader(getattr(lc, n)))
load_dit, lc.load_quantized_dit = lc.load_quantized_dit, dit_once
lc.get_audio_encoder = once(lc.get_audio_encoder, "audio_encoder")
lc.get_audio_feature_extractor = once(lc.get_audio_feature_extractor, "audio_features")
lc.Separator = once(lc.Separator, "separator")
init, cp = dist.init_process_group, lc.context_parallel_util.init_context_parallel
lc.dist.init_process_group = once(lambda *a, **k: init(*a, **k) or True, "dist")
lc.context_parallel_util.init_context_parallel = once(lambda *a, **k: cp(*a, **k) or True, "cp")

for it in items:
    with wave.open(it["audio"]) as f:
        frames = math.ceil(f.getnframes() / f.getframerate() * 25)
    out = Path(it["out"])
    work = out.with_suffix("")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "in.json").write_text(json.dumps({"prompt": it["prompt"], "cond_image": it["image"], "cond_audio": {"person1": it["audio"]}}))
    sys.argv = ["x", "--checkpoint_dir", str(weights / "LongCat-Video-Avatar-1.6"), "--stage_1", "ai2v", "--input_json", str(work / "in.json"),
                "--output_dir", str(work / "o"), "--resolution", "720p" if h > 480 else "480p",
                "--num_segments", str(1 + max(0, math.ceil((frames - 93) / 80))), "--use_distill", "--use_int8",
                "--model_type", "avatar-v1.6", "--mix_steps", "4", "--mix_alpha", "1.0"]
    lc.generate(lc._parse_args())
    made = sorted((work / "o").glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    if not made:
        sys.exit(f"no clip for {it['id']}")
    made[-1].rename(out)
    print(f"{it['id']} finished", flush=True)
