"""Lightweight .env loader (never logs or prints secret values)."""

from __future__ import annotations

import os
from pathlib import Path


def load_env_file(env_path: str | Path = ".env") -> list[str]:
    """Load key=value pairs from a .env file into os.environ using setdefault."""
    path = Path(env_path)
    if not path.exists() or not path.is_file():
        return []
    loaded_keys: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key and val:
            os.environ.setdefault(key, val)
            loaded_keys.append(key)
    return loaded_keys
