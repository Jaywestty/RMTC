"""Resolving the repository to check: a local directory or a public URL."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class SourceError(RuntimeError):
    """The repository could not be located or cloned."""


def _remove_tree(path: Path) -> None:
    """Remove a directory, clearing read-only flags (git objects on Windows)."""

    def retry(func, name, exc) -> None:
        try:
            os.chmod(name, stat.S_IWRITE)
            func(name)
        except OSError:
            pass

    shutil.rmtree(path, onexc=retry)


def is_url(source: str) -> bool:
    """True for http(s), ssh, git and file style repository URLs."""
    return "://" in source or source.startswith("git@")


@contextmanager
def prepared_repo(source: str | Path) -> Iterator[Path]:
    """Yield a local directory for the repository, cloning URLs into a temp dir."""
    text = str(source)
    if not is_url(text):
        path = Path(text)
        if not path.is_dir():
            raise SourceError(f"repository directory not found: {path}")
        yield path
        return
    if shutil.which("git") is None:
        raise SourceError("git is needed to clone a repository URL but was not found")
    target = Path(tempfile.mkdtemp(prefix="rmtc-repo-"))
    try:
        try:
            subprocess.run(
                ["git", "clone", "--depth", "1", "--quiet", text, str(target / "repo")],
                check=True,
                capture_output=True,
                text=True,
                timeout=300,
            )
        except subprocess.CalledProcessError as exc:
            message = (exc.stderr or exc.stdout or "").strip()
            raise SourceError(f"could not clone {text}: {message}") from exc
        except subprocess.TimeoutExpired as exc:
            raise SourceError(f"cloning {text} timed out") from exc
        yield target / "repo"
    finally:
        _remove_tree(target)
