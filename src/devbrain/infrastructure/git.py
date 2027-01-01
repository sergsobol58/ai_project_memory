import logging
import os
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from devbrain.application.ports import Commit
from devbrain.domain.errors import ValidationError
from devbrain.domain.project import ProjectLocation

_LOG = logging.getLogger(__name__)
_TIMEOUT_SECONDS = 5
_RENAME_COMMITS = 500
_COMMITS = 500
_COMMIT_ID = re.compile(r"[0-9a-f]{40,64}")
# Settings of a copied repository could otherwise make Git start programs.
_SAFE = ("-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "--no-optional-locks")
# A partial clone fetches missing objects by itself, through a command its settings can name.
_OFFLINE = {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none"}
_RENAME = re.compile(r"R\d{3}")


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


def list_files(root: Path, patterns: Sequence[str], ignored: Sequence[str]) -> list[str] | None:
    """Files Git does not ignore, tracked or new; None outside a repository."""
    output = _git(
        root,
        "ls-files",
        "-z",
        "--cached",
        "--others",
        "--exclude-standard",
        "--",
        *(f":(glob){pattern}" for pattern in patterns),
        *(f":(exclude,glob){pattern}" for pattern in ignored),
    )
    if output is None:
        if _git(root, "rev-parse", "--git-dir") is not None:
            raise ValidationError("git could not list the files of this project")
        return None
    return sorted({path for path in output.split("\0") if path})


def renames(root: Path) -> list[tuple[str, str]]:
    """Renames in recent history, oldest first."""
    try:
        output = _git(
            root,
            "log",
            f"--max-count={_RENAME_COMMITS}",
            "--diff-filter=R",
            "--find-renames",
            "--name-status",
            "--format=",
            "-z",
        )
    except ValidationError:  # too slow in a huge repository: treat the history as unknown
        return []
    parts = [part.strip("\n") for part in (output or "").split("\0")]
    found = [
        (parts[position + 1], parts[position + 2])
        for position, part in enumerate(parts[:-2])
        if _RENAME.fullmatch(part)
    ]
    return found[::-1]


class GitHistory:
    """Commit messages of one checkout."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def commits(self, after: str | None = None) -> list[Commit]:
        known = after if after and _COMMIT_ID.fullmatch(after) else None
        output = _git(
            self._root,
            "log",
            f"--max-count={_COMMITS}",
            "--format=%H%n%B",
            "-z",
            f"{known}..HEAD" if known else "HEAD",
        )
        if output is None:  # no commits yet, or history was rewritten and cleaned
            return self.commits() if known else []
        entries = [entry.strip().partition("\n") for entry in output.split("\0") if entry.strip()]
        return [Commit(commit_id, message) for commit_id, _, message in reversed(entries)]


def _git(directory: Path, *args: str) -> str | None:
    """Run a read-only Git query; None when Git is missing or the query has no answer."""
    # Variables such as GIT_DIR, set inside Git hooks, would point at another repository.
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env |= _OFFLINE
    try:
        result = subprocess.run(  # noqa: S603 - fixed program, no shell
            ["git", *_SAFE, "-C", str(directory), *args],  # noqa: S607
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
    _LOG.debug("git %s in %s: exit %s", args[0], directory, result.returncode)
    return result.stdout.strip() if result.returncode == 0 else None
