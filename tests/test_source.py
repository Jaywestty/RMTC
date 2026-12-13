import shutil
import subprocess

import pytest

from rmtc.source import SourceError, is_url, prepared_repo

requires_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def test_is_url():
    assert is_url("https://github.com/Jaywestty/RMTC.git")
    assert is_url("git@github.com:Jaywestty/RMTC.git")
    assert is_url("file:///tmp/repo")
    assert not is_url(".")
    assert not is_url(r"C:\Users\me\project")
    assert not is_url("examples/working-app")


def test_local_directory_passes_through(tmp_path):
    with prepared_repo(tmp_path) as path:
        assert path == tmp_path


def test_missing_directory_raises(tmp_path):
    with pytest.raises(SourceError, match="not found"):
        with prepared_repo(tmp_path / "does-not-exist"):
            pass


def _make_git_repo(path):
    path.mkdir()
    (path / "README.md").write_text("# hi\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)
    subprocess.run(["git", "add", "."], cwd=path, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-q",
            "-m",
            "init",
        ],
        cwd=path,
        check=True,
    )


@requires_git
def test_clones_a_url_into_a_temp_directory(tmp_path):
    origin = tmp_path / "origin"
    _make_git_repo(origin)
    with prepared_repo(origin.as_uri()) as path:
        assert (path / "README.md").read_text(encoding="utf-8") == "# hi\n"
        cloned = path
    assert not cloned.exists()


@requires_git
def test_bad_url_raises(tmp_path):
    with pytest.raises(SourceError, match="could not clone"):
        with prepared_repo((tmp_path / "missing").as_uri()):
            pass
