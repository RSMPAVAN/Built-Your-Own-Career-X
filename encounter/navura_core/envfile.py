"""Read and update the project's .env without ever printing values."""

from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"


def read_env(path: Path = ENV_PATH) -> dict[str, str]:
    """Parse KEY=VALUE lines. Strips inline comments and surrounding quotes."""
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if value[:1] in ('"', "'") and value[-1:] == value[:1] and len(value) >= 2:
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].strip()
        env[key.strip()] = value
    return env


def set_env_value(key: str, value: str, path: Path = ENV_PATH) -> None:
    """Set KEY in .env, keeping every other line (and any comment on that line) as is."""
    lines = path.read_text().splitlines() if path.exists() else []
    new_line = f"{key}={value}"
    for i, raw in enumerate(lines):
        if raw.strip().startswith(f"{key}="):
            comment = ""
            rest = raw.split("=", 1)[1]
            if " #" in rest:
                comment = "  #" + rest.split(" #", 1)[1]
            lines[i] = new_line + comment
            break
    else:
        lines.append(new_line)
    path.write_text("\n".join(lines) + "\n")
    path.chmod(0o600)
