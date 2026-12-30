import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from devbrain.bootstrap import Application, Workspace


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """No test may touch the real ~/.devbrain."""
    home = tmp_path / "devbrain-home"
    monkeypatch.setenv("DEVBRAIN_HOME", str(home))
    return home


@pytest.fixture
def application(isolated_home: Path) -> Application:
    return Application(isolated_home)


@pytest.fixture
def make_workspace(application: Application, tmp_path: Path) -> Callable[[str], Workspace]:
    def make(name: str) -> Workspace:
        directory = tmp_path / name
        directory.mkdir()
        application.projects.initialize(directory)
        return application.open(directory)

    return make


@pytest.fixture
def workspace(make_workspace: Callable[[str], Workspace]) -> Workspace:
    return make_workspace("app")


@pytest.fixture
def git(tmp_path: Path) -> Callable[..., None]:
    def run(directory: Path, *args: str) -> None:
        identity = ["-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
        subprocess.run(
            ["git", "-C", str(directory), *identity, "-c", "commit.gpgsign=false", *args],
            check=True,
            capture_output=True,
        )

    return run
