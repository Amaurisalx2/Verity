"""Read a `.env` file (KEY=value lines) into the process environment, so a key can live in a git-ignored file instead of the shell.
Variables already set in the environment win. Only the current folder's `.env` is read."""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(path: Path | None = None) -> list[str]:
    """Set the variables found in `path` (default `.env`) that are not already set; return their names."""
    p = path or Path(".env")
    if not p.is_file():
        return []
    loaded: list[str] = []
    for raw in p.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value
            loaded.append(key)
    return loaded
