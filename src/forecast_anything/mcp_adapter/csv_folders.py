"""Approved folders of CSV and Excel files as the assistant sees them, without the user's home path.

The assistant cannot list the filesystem, so diagnostics show each approved
folder with the CSV and Excel files it holds. Folders under the home directory are shown
as ``~/...`` and others only by their last name (``.../shared``), so neither
the account name nor the folder's full path reaches the model. A CSV location
may then be given as a full path, a ``~/`` path, a shown folder label followed
by a file (``.../shared/sales.csv``), or a path relative to the only approved
folder; the adapter expands it before the usual boundary checks.
"""

from __future__ import annotations

import os
from pathlib import Path

MAX_FILES = 50
_EXTENSIONS = (".csv", ".tsv", ".xlsx", ".xlsm")
_IGNORED = (".", "~$")  # Hidden files, and the locks Excel leaves while a file is open.
_MAX_DEPTH = 3


def display(path: Path) -> str:
    """A path for the assistant: ``~/...`` inside the home directory."""
    home = Path.home().resolve()
    try:
        relative = path.resolve().relative_to(home)
    except ValueError:
        return ".../" + path.name
    return "~" if relative == Path(".") else "~/" + relative.as_posix()


def _csv_files(root: Path) -> tuple[list[str], bool]:
    found: list[str] = []
    for directory, subdirectories, files in os.walk(root):
        depth = len(Path(directory).relative_to(root).parts)
        subdirectories[:] = sorted(
            name
            for name in subdirectories
            if not name.startswith(".") and depth + 1 < _MAX_DEPTH
        )
        for name in sorted(files):
            if name.startswith(_IGNORED) or not name.lower().endswith(_EXTENSIONS):
                continue
            found.append((Path(directory) / name).relative_to(root).as_posix())
            if len(found) > MAX_FILES:
                return found[:MAX_FILES], True
    return found, False


def folders(roots) -> list[dict]:
    """Each readable approved folder with up to MAX_FILES data files inside it."""
    result = []
    for root in roots:
        root = Path(root)
        try:
            files, truncated = _csv_files(root) if root.is_dir() else ([], False)
        except OSError:
            files, truncated = [], False
        result.append(
            {"folder": display(root), "files": files, "files_truncated": truncated}
        )
    return result


def expand_location(location: str, roots) -> str:
    """Turn a ``~/`` path or a path relative to the only folder into a full path.

    Anything else is returned unchanged, so the boundary checks still decide.
    """
    roots = tuple(roots)
    for root in roots:
        label = display(Path(root)) + "/"
        if label.startswith(".../") and location.startswith(label):
            return str(Path(root) / location[len(label) :])
    if location.startswith("~/"):
        return str(Path.home() / location[2:])
    if not Path(location).is_absolute() and len(roots) == 1:
        return str(Path(roots[0]) / location)
    return location
