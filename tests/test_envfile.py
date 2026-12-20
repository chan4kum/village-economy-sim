"""The stdlib .env loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.envfile import DEFAULT_ENV_PATH, load_env_file


def write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / ".env"
    p.write_text(text)
    return p


def test_parses_comments_blanks_export_and_quotes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("A_KEY", "B_KEY", "C_KEY", "D_KEY"):
        monkeypatch.delenv(k, raising=False)
    path = write(tmp_path, '# comment\n\nA_KEY=plain\nexport B_KEY="double quoted"\nC_KEY=\'single\'\n'
                           'D_KEY=value # trailing comment\nnot a pair\n')
    loaded = load_env_file(path)
    assert loaded == {"A_KEY": "plain", "B_KEY": "double quoted", "C_KEY": "single", "D_KEY": "value"}
    import os
    assert os.environ["B_KEY"] == "double quoted"


def test_does_not_override_existing_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "from-shell")
    loaded = load_env_file(write(tmp_path, "GROQ_API_KEY=from-file\n"))
    import os
    assert os.environ["GROQ_API_KEY"] == "from-shell" and loaded == {}


def test_override_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VILLAGE_MAYOR", "groq")
    load_env_file(write(tmp_path, "VILLAGE_MAYOR=opencode\n"), override=True)
    import os
    assert os.environ["VILLAGE_MAYOR"] == "opencode"


def test_missing_file_is_a_no_op(tmp_path: Path) -> None:
    assert load_env_file(tmp_path / "nope.env") == {}


def test_default_path_is_project_root() -> None:
    assert DEFAULT_ENV_PATH == Path(__file__).resolve().parent.parent / ".env"
