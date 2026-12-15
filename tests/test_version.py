"""The release workflow checks tags against pyproject.toml, so the app must report that version."""

import tomllib
from pathlib import Path

from yt_learn import __version__

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_version_comes_from_pyproject():
    with PYPROJECT.open("rb") as f:
        assert __version__ == tomllib.load(f)["project"]["version"]
