"""Run a composite job manifest: python -m gpu_jobs.composite.run --job <dir>/job.json [--backend fake|dry-run|real]"""

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gpu_jobs.lib.runner import main

if __name__ == "__main__":
    sys.exit(main(default_kind="composite"))
