"""Test-wide setup: keep the LLM mayor off so tests never reach the network.

Set before ``app.main`` is imported; ``load_env_file`` never overrides an existing
variable, so a developer's ``.env`` with ``VILLAGE_MAYOR=groq`` cannot leak in.
"""

from __future__ import annotations

import os

os.environ["VILLAGE_MAYOR"] = "none"
os.environ["VILLAGE_BRAINS"] = "off"
