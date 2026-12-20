"""Minimal ``.env`` loader (standard library only).

Reads ``KEY=VALUE`` lines into ``os.environ`` so API keys can live in a
git-ignored ``.env`` file in the project root instead of being exported in every
shell. Supports blank lines, ``#`` comments, an optional ``export`` prefix,
single/double quotes and trailing `` # comments`` on unquoted values. Variables
already set in the environment win unless ``override=True``.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def _value(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw.split(" #", 1)[0].strip()


def load_env_file(path: Path | str = DEFAULT_ENV_PATH, override: bool = False) -> dict[str, str]:
    """Load ``path`` into ``os.environ``.

    Returns the variables that were set (never logs or prints values). A missing
    file is not an error.
    """
    path = Path(path)
    if not path.is_file():
        return {}
    loaded: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _LINE.match(line)
        if not match:
            continue
        key, value = match.group(1), _value(match.group(2))
        if override or key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded
