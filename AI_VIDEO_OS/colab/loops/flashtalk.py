"""SoulX-FlashTalk: load once, loop over the shots. Chunking follows generate_video.py (stream mode) at the pinned commit."""
import json
import subprocess
import sys
from collections import deque
from pathlib import Path

items, weights, w, h, mib = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]), *map(int, sys.argv[3:6])
import yaml  # noqa: E402

cfg = Path("flash_talk/configs/infer_params.yaml")       # the size is read from here on import; the default is portrait
cfg.write_text(yaml.safe_dump({**yaml.safe_load(cfg.read_text()), "width": w, "height": h}))

import librosa  # noqa: E402
import numpy as np  # noqa: E402
from flash_talk.inference import get_audio_embedding, get_base_data, get_pipeline, infer_params as P, run_pipeline  # noqa: E402

pipe = get_pipeline(world_size=1, ckpt_dir=str(weights / "FlashTalk"), wav2vec_dir=str(weights / "wav2vec"), cpu_offload=mib < 70_000)
sr, fps, motion = P["sample_rate"], P["tgt_fps"], P["motion_frames_num"]
step = (P["frame_num"] - motion) * sr // fps
for it in items:
    get_base_data(pipe, input_prompt=it["prompt"], cond_image=it["image"], base_seed=it["seed"])
    x, _ = librosa.load(it["audio"], sr=sr, mono=True)
    x = np.pad(x, (0, -len(x) % step))
    keep = sr * P["cached_audio_duration"]
    dq = deque([0.0] * keep, maxlen=keep)
    end = P["cached_audio_duration"] * fps
    tmp = Path(it["out"]).with_suffix(".part.mp4")
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps),
                            "-i", "-", "-c:v", "libx264", "-crf", "12", "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE)
    for k, part in enumerate(x.reshape(-1, step)):
        dq.extend(part.tolist())
        v = run_pipeline(pipe, get_audio_embedding(pipe, np.array(dq), end - P["frame_num"], end))[motion:]
        enc.stdin.write(v.cpu().numpy().astype(np.uint8).tobytes())
        print(f"{it['id']} chunk {k + 1}", flush=True)
    enc.stdin.close()
    if enc.wait():
        sys.exit("encode failed")
    tmp.rename(it["out"])
