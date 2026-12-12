"""Restoration and conversion steps that are NOT installed yet (spec §8 stage 8; M5/M6).

    DeepFilterNet (denoise) → VoiceFixer (restore) → AudioSR (rebuild highs to 48 kHz)
    Seed-VC (clean take → guest timbre); OpenVoice v2 / RVC fallbacks

Each step is a `Step` with a fixed interface `(src, dst, **opts) -> dst`. Until the owner
approves the install (DEPENDENCIES.md "Later, by milestone"), calling one raises
`NotInstalled` with what is missing; nothing is installed from here. Seed-VC and AudioSR run
on RunPod through `gpu_jobs/voice_convert/`; DeepFilterNet and VoiceFixer can run on the Mac.
"""

from __future__ import annotations

import importlib.util
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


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

    def available(self) -> bool:
        if self.python_module and importlib.util.find_spec(self.python_module) is not None:
            return True
        return bool(self.cli and shutil.which(self.cli))

    def require(self) -> None:
        if not self.available():
            raise NotInstalled(f"{self.name} is not installed (planned for {self.milestone}, "
                               f"runs on {self.where}). {self.note}".strip())


DEEPFILTERNET = Step("DeepFilterNet", "M5", "Mac", "df", "deepFilter",
                     "Command once installed: deepFilter <in.wav> -o <out_dir>")
VOICEFIXER = Step("VoiceFixer", "M5", "Mac", "voicefixer", "voicefixer",
                  "Command once installed: voicefixer --infile in.wav --outfile out.wav --mode 0")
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


denoise = _not_yet(DEEPFILTERNET)
restore = _not_yet(VOICEFIXER)
super_resolve = _not_yet(AUDIOSR)
convert_voice = _not_yet(SEED_VC)


def status() -> dict[str, bool]:
    return {name: s.available() for name, s in STEPS.items()}
