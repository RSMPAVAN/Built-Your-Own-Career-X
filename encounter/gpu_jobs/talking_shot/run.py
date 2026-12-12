"""Run a talking_shot job manifest: python -m gpu_jobs.talking_shot.run --job <dir>/job.json [--backend fake|dry-run|real]"""

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gpu_jobs.lib.runner import main

if __name__ == "__main__":
    sys.exit(main(default_kind="talking"))
