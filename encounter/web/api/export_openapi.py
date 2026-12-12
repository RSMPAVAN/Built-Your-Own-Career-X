"""Write `web/api/openapi.json` from the FastAPI app (the frontend generates its types from it).

    PYTHONPATH=. .venv/bin/python web/api/export_openapi.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from web.api.app import Settings, create_app  # noqa: E402


def export(out: Path = HERE / "openapi.json") -> Path:
    with tempfile.TemporaryDirectory() as tmp:  # no real .env, no real database
        app = create_app(Settings(root=Path(tmp), env={}, background=False))
        spec = app.openapi()
    out.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n")
    return out


if __name__ == "__main__":
    print(export())
