"""Swap or remove a file in the game folder when Windows briefly holds it (library).

A running game or launcher, an antivirus scan of a file just written, or the search indexer can keep a
handle open for a moment, and Windows then refuses to replace or delete the file (PermissionError).
These helpers retry for about two seconds; if the file stays locked they raise FileInUse, which names
the file and what to close, and nothing has been changed.

A read-only file (some stores and older patches set the attribute) also refuses replacement on Windows
with the same error, though nothing holds it. The helpers clear that attribute first and give it back:
a replaced file keeps the read-only attribute it had, and a failed attempt restores it.
"""
from __future__ import annotations

import os
import stat
import time
from pathlib import Path

ATTEMPTS = 8  # 0.05 + 0.1 + 0.2 + 0.4 + 0.5 * 3 seconds of waiting at most


class FileInUse(PermissionError):
    """The file stayed locked by another program; the operation did nothing."""


def _retry(action, path: Path, what: str) -> None:
    for attempt in range(ATTEMPTS):
        try:
            action()
            return
        except PermissionError as error:
            last = error
            if attempt < ATTEMPTS - 1:
                time.sleep(min(0.05 * 2 ** attempt, 0.5))
    raise FileInUse(f"cannot {what} {path}: another program has it open (the game, its launcher, or an "
                    f"antivirus scan). Close the game and its launcher, wait a moment, and run it again; "
                    f"nothing was changed. ({last})") from last


def _clear_read_only(path: Path) -> bool:
    """Make an existing read-only file writable; return whether it was read-only."""
    try:
        mode = os.stat(path, follow_symlinks=False).st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode) or mode & stat.S_IWRITE:
        return False
    os.chmod(path, mode | stat.S_IWRITE)
    return True


def _set_read_only(path: Path) -> None:
    os.chmod(path, os.stat(path).st_mode & ~(stat.S_IWRITE | stat.S_IWGRP | stat.S_IWOTH))


def replace_file(source: Path, target: Path) -> None:
    """os.replace(source, target), retried while Windows holds either file; keeps target's read-only bit."""
    was_read_only = _clear_read_only(Path(target))
    try:
        _retry(lambda: os.replace(source, target), Path(target), "replace")
    except BaseException:
        if was_read_only and Path(target).is_file():
            _set_read_only(Path(target))
        raise
    if was_read_only:
        _set_read_only(Path(target))


def remove_file(path: Path) -> None:
    """Delete a file, retried while Windows holds it (a read-only file included)."""
    was_read_only = _clear_read_only(Path(path))
    try:
        _retry(lambda: Path(path).unlink(), Path(path), "remove")
    except BaseException:
        if was_read_only and Path(path).is_file():
            _set_read_only(Path(path))
        raise
