"""Load secrets from `.env` only (never commit secrets)."""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(path: str | Path | None = None, *, override: bool = False) -> Path | None:
    """
    Minimal .env loader (no third-party dependency).
    Lines: KEY=VALUE, optional export prefix, # comments.
    Does not invent values; only reads the file into os.environ.
    """
    candidates: list[Path] = []
    if path is not None:
        candidates.append(Path(path))
    else:
        here = Path(__file__).resolve()
        candidates.extend(
            [
                Path.cwd() / ".env",
                here.parent.parent / ".env",
                here.parent / ".env",
            ]
        )

    env_path = next((p for p in candidates if p.is_file()), None)
    if env_path is None:
        return None

    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip("'").strip('"')
        if not key:
            continue
        if override or key not in os.environ:
            os.environ[key] = val
    return env_path


def require_env(name: str) -> str:
    load_dotenv()
    val = os.environ.get(name, "").strip()
    if not val:
        raise RuntimeError(f"Missing secret {name}: set it in .env (not in the repo)")
    return val
