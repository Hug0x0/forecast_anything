"""Every install command names a Python the package supports."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_public_install_command_asks_uv_for_a_supported_python():
    """uv picks an older system Python otherwise, and the install fails."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    files = [
        path
        for folder in ("docs", "packaging", "site/src")
        for path in (ROOT / folder).rglob("*")
        if path.suffix in {".md", ".py", ".sh", ".tsx"}
        and not {"superpowers", "node_modules"} & set(path.parts)
    ]
    commands = [
        line
        for path in [ROOT / "README.md", *files]
        for line in path.read_text(encoding="utf-8").splitlines()
        if '"forecast-anything[mcp]"' in line
    ]

    assert project["project"]["requires-python"] == ">=3.12"
    assert len(commands) > 10
    assert [line for line in commands if "--python 3.12" not in line] == []
