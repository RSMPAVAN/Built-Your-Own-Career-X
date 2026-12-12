"""Localhost-only access without a login (spec §14.5, §21.6).

- Host check on every request (DNS-rebinding guard).
- Same-origin check on every write (POST/PUT/PATCH/DELETE): `Origin` must be the site's
  own origin or the Vite dev server. Non-browser clients (the CLI) send it explicitly.
"""

from __future__ import annotations

PORT = 8787
DEV_PORT = 5173
ALLOWED_HOSTS = frozenset({
    f"127.0.0.1:{PORT}", f"localhost:{PORT}",
    f"127.0.0.1:{DEV_PORT}", f"localhost:{DEV_PORT}",  # Vite dev proxy keeps the browser's Host
})
ALLOWED_ORIGINS = frozenset({
    f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}",
    f"http://127.0.0.1:{DEV_PORT}", f"http://localhost:{DEV_PORT}",
})
SITE_ORIGIN = f"http://127.0.0.1:{PORT}"
WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def host_ok(host: str | None, allowed: frozenset[str] = ALLOWED_HOSTS) -> bool:
    return bool(host) and host.lower() in allowed


def origin_ok(method: str, origin: str | None, allowed: frozenset[str] = ALLOWED_ORIGINS) -> bool:
    if method.upper() not in WRITE_METHODS:
        return True
    return bool(origin) and origin.rstrip("/").lower() in allowed


# ---- settings from .env (values are never printed or logged) ------------------

def load_env() -> dict[str, str]:
    """`.env` values overlaid by the process environment."""
    import os

    from navura_core.envfile import read_env

    return {**read_env(), **{k: v for k, v in os.environ.items()}}


def env_int(env: dict[str, str], key: str, default: int) -> int:
    try:
        return int(str(env.get(key, "")).strip() or default)
    except ValueError:
        return default


def env_float(env: dict[str, str], key: str, default: float) -> float:
    try:
        return float(str(env.get(key, "")).strip() or default)
    except ValueError:
        return default
