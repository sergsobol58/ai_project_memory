import os
import subprocess
from pathlib import Path

from devbrain.domain.errors import ValidationError
from devbrain.domain.project import ProjectLocation

_TIMEOUT_SECONDS = 5


class GitProjectLocator:
    def locate(self, directory: Path) -> ProjectLocation:
        directory = directory.expanduser().resolve()
        if not directory.is_dir():
            raise ValidationError(f"not a directory: {directory}")
        paths = _git(
            directory, "rev-parse", "--path-format=absolute", "--git-common-dir", "--show-toplevel"
        )
        if paths is None:
            return ProjectLocation(identity=str(directory), root=directory, is_git=False)
        common_dir, root = paths.split("\n")
        return ProjectLocation(
            identity=str(Path(common_dir).resolve()),
            root=Path(root).resolve(),
            is_git=True,
            branch=_git(directory, "symbolic-ref", "--short", "-q", "HEAD"),
            commit=_git(directory, "rev-parse", "--verify", "-q", "HEAD"),
        )


def _git(directory: Path, *args: str) -> str | None:
    """Run a read-only Git query; None when Git is missing or the query has no answer."""
    # Variables such as GIT_DIR, set inside Git hooks, would point at another repository.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    try:
        result = subprocess.run(  # noqa: S603 - fixed program, no shell
            ["git", "-C", str(directory), *args],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
            env=env,
            check=False,
        )
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired as error:
        raise ValidationError(f"git did not answer in {_TIMEOUT_SECONDS} s") from error
    return result.stdout.strip() if result.returncode == 0 else None
