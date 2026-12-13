"""Restoration and conversion steps (spec §8 stage 8; M5/M6).

    DeepFilterNet (denoise) → VoiceFixer (restore) → AudioSR (rebuild highs to 48 kHz)
    Seed-VC (clean take → guest timbre); OpenVoice v2 / RVC fallbacks

Each step is a `Step` with a fixed interface `(src, dst, **opts) -> dst`; a missing tool
raises `NotInstalled`. Seed-VC and AudioSR run on RunPod through `gpu_jobs/voice_convert/`.
DeepFilterNet and VoiceFixer run on the Mac, each in its own venv under `.venv-tools/<venv>/`
(M5, 2026-12-13): their pins clash with the main venv (DeepFilterNet 0.5.6 needs torchaudio
< 2.1 and numpy 1.x; VoiceFixer 0.1.3 needs librosa 0.9 and torch >= 2.1). Nothing is installed from here.
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

TOOLS_DIR = Path(__file__).resolve().parents[2] / ".venv-tools"


class NotInstalled(RuntimeError):
    """The tool for this step is not installed (yet). Message says what and where."""


@dataclass(frozen=True)
class Step:
    name: str
    milestone: str
    where: str
    python_module: str | None = None
    cli: str | None = None
    note: str = ""
    venv: str | None = None   # .venv-tools/<venv>/bin/<cli> (Mac tools with clashing pins)

    def cli_path(self) -> str | None:
        if not self.cli:
            return None
        if self.venv:
            p = TOOLS_DIR / self.venv / "bin" / self.cli
            if p.exists():
                return str(p)
        return shutil.which(self.cli)

    def available(self) -> bool:
        if self.cli_path():
            return True
        return bool(self.python_module and importlib.util.find_spec(self.python_module) is not None)

    def require(self) -> None:
        if not self.available():
            raise NotInstalled(f"{self.name} is not installed (planned for {self.milestone}, "
                               f"runs on {self.where}). {self.note}".strip())


DEEPFILTERNET = Step("DeepFilterNet", "M5", "Mac", None, "deepFilter",
                     "Install: .venv-tools/deepfilter (torch 2.0.1, torchaudio 2.0.2, deepfilternet 0.5.6)",
                     venv="deepfilter")
VOICEFIXER = Step("VoiceFixer", "M5", "Mac", None, "voicefixer",
                  "Install: .venv-tools/voicefixer (torch 2.1.2, numpy<1.24, librosa 0.9.2, "
                  "setuptools<70, voicefixer 0.1.3)", venv="voicefixer")
AUDIOSR = Step("AudioSR", "M6", "RunPod (gpu_jobs/voice_convert)", "audiosr", "audiosr",
               "Command once installed: audiosr -i in.wav -s <out_dir> --model_name speech")
SEED_VC = Step("Seed-VC", "M6", "RunPod (gpu_jobs/voice_convert)", "seed_vc", None,
               "Runs from the Seed-VC repo: python inference.py --source ... --target ...")
STEPS = {s.name: s for s in (DEEPFILTERNET, VOICEFIXER, AUDIOSR, SEED_VC)}


def _not_yet(step: Step) -> Callable[..., Path]:
    def fn(src: Path | str, dst: Path | str, **opts) -> Path:
        step.require()
        # TODO(M5/M6): call the tool once installed and pinned; keep this signature.
        raise NotImplementedError(f"{step.name} wrapper is written once the tool is installed")
    fn.__name__ = step.name.lower().replace("-", "_")
    fn.__doc__ = f"{step.name}: (src, dst, **opts) -> dst. {step.note}"
    return fn


def denoise(src: Path | str, dst: Path | str, *, runner: Callable = subprocess.run, **opts) -> Path:
    """DeepFilterNet3: `deepFilter <src> -o <dir>` (writes <stem>_DeepFilterNet3.wav, 48 kHz) -> dst."""
    DEEPFILTERNET.require()
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        runner([DEEPFILTERNET.cli_path(), str(src), "-o", tmp], check=True, capture_output=True)
        out = next(Path(tmp).glob("*.wav"))
        out.replace(dst)
    return dst


def restore(src: Path | str, dst: Path | str, *, mode: int = 0, runner: Callable = subprocess.run,
            **opts) -> Path:
    """VoiceFixer (speech restoration, 44.1 kHz): mode 0 = original model, 1 = with
    pre-processing, 2 = train mode (for very degraded audio). CPU on the Mac."""
    VOICEFIXER.require()
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".part.wav")
    runner([VOICEFIXER.cli_path(), "--infile", str(src), "--outfile", str(tmp), "--mode", str(mode),
            "--disable-cuda"], check=True, capture_output=True)
    tmp.replace(dst)
    return dst

super_resolve = _not_yet(AUDIOSR)
convert_voice = _not_yet(SEED_VC)


def status() -> dict[str, bool]:
    return {name: s.available() for name, s in STEPS.items()}
