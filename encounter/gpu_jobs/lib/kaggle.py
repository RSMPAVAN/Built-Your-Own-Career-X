"""Kaggle notebook twin (spec §10 fallback): writes `gpu_jobs/<kind>/kaggle/` =
`kernel-metadata.json` (private, GPU, internet, dataset_sources) + a notebook that runs the
same runner with the real backend at 480p/low-VRAM.

    python -m gpu_jobs.lib.kaggle            # (re)generate all three folders

Never pushes. The GPU bridge (backend agent) replaces KAGGLE_USERNAME, versions the job
folder as the `encounter-job-<kind>` dataset (job.json + inputs + a `code/gpu_jobs` copy),
then runs `kaggle kernels push -p gpu_jobs/<kind>/kaggle`.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
USER = "KAGGLE_USERNAME"
KINDS = {"talking_shot": "talking", "composite": "composite", "voice_convert": "voice_convert"}


def metadata(folder: str) -> dict:
    slug = f"encounter-{folder.replace('_', '-')}"
    return {
        "id": f"{USER}/{slug}",
        "title": slug,
        "code_file": f"{slug}.ipynb",
        "language": "python",
        "kernel_type": "notebook",
        "is_private": True,
        "enable_gpu": True,
        "enable_tpu": False,
        "enable_internet": True,
        "dataset_sources": [f"{USER}/encounter-weights-{folder.replace('_', '-')}",
                            f"{USER}/encounter-job-{folder.replace('_', '-')}"],
        "competition_sources": [],
        "kernel_sources": [],
        "model_sources": [],
    }


def _cell(kind: str, src: str) -> dict:
    lines = src.strip("\n").splitlines(keepends=True)
    c = {"cell_type": kind, "metadata": {}, "source": lines}
    if kind == "code":
        c.update({"execution_count": None, "outputs": []})
    return c


def notebook(folder: str) -> dict:
    slug = folder.replace("_", "-")
    cells = [
        _cell("markdown", f"""
# The Encounter: {folder} (Kaggle twin)
Same runner as RunPod (`gpu_jobs/lib/runner.py`), real backend, 480p / low VRAM.
Inputs: dataset `encounter-job-{slug}` (job.json, inputs, `code/gpu_jobs`) and
`encounter-weights-{slug}` (pinned weights, see `gpu_jobs/pins.env`). Outputs and
`results.json` land in `/kaggle/working/out` (kernel output). Resumable: re-run skips done items.
"""),
        _cell("code", f"""
import os, shutil, subprocess, sys, json, glob
from pathlib import Path
IN = Path('/kaggle/input')
JOB_SRC = next(IN.glob('**/job.json')).parent
WEIGHTS = next(p for p in IN.iterdir() if p.name.startswith('encounter-weights'))
WORK = Path('/kaggle/working'); JOB = WORK / 'job'; VOL = WORK / 'vol'
if not JOB.exists():
    shutil.copytree(JOB_SRC, JOB)
(VOL / 'repos').mkdir(parents=True, exist_ok=True); (VOL / 'venvs').mkdir(exist_ok=True)
if not (VOL / 'weights').exists():
    (VOL / 'weights').symlink_to(WEIGHTS)
os.environ['ENC_VOLUME'] = str(VOL)
sys.path.insert(0, str(JOB / 'code'))
print(JOB_SRC, WEIGHTS)
"""),
        _cell("code", """
# Environment: Kaggle images already ship torch + CUDA. The kinds' commands call
# $ENC_VOLUME/venvs/<name>/bin/python; on Kaggle those point at the system python.
# TODO(M6): pip install the pinned repo requirements here (same pins as setup_pod.sh).
import subprocess, sys
for name in ('infinitetalk', 'realesrgan', 'qwen', 'seedvc', 'audiosr', 'hf'):
    b = VOL / 'venvs' / name / 'bin'; b.mkdir(parents=True, exist_ok=True)
    if not (b / 'python').exists():
        (b / 'python').symlink_to(sys.executable)
"""),
        _cell("code", """
# Low VRAM on Kaggle: force 480p + low_vram for video items (one resolution per episode, §21.2).
job = json.loads((JOB / 'job.json').read_text())
items = job['items'] if isinstance(job, dict) else job
for it in items:
    if it['kind'] in ('talking', 'composite'):
        it['resolution'] = '480p'
        it.setdefault('params', {})['low_vram'] = True
(JOB / 'job.json').write_text(json.dumps(job, indent=1))
"""),
        _cell("code", f"""
r = subprocess.run([sys.executable, '-m', 'gpu_jobs.{folder}.run', '--job', str(JOB / 'job.json'),
                    '--out', str(WORK / 'out'), '--backend', 'real'], cwd=JOB / 'code')
print(open(WORK / 'out' / 'results.json').read()[:4000])
"""),
    ]
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                        "name": "python3"},
                                         "language_info": {"name": "python"}},
            "nbformat": 4, "nbformat_minor": 5}


def write_all(root: Path = ROOT) -> list[Path]:
    out = []
    for folder in KINDS:
        d = root / folder / "kaggle"
        d.mkdir(parents=True, exist_ok=True)
        meta = metadata(folder)
        (d / "kernel-metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
        (d / meta["code_file"]).write_text(json.dumps(notebook(folder), indent=1) + "\n")
        out.append(d)
    return out


if __name__ == "__main__":
    for d in write_all():
        print(d)
