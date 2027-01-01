"""Edits settings files without touching what other tools or people put there."""

import json
import re
import shlex
import tomllib
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

from devbrain.application.integrations import Launch, ManagedFile
from devbrain.domain.errors import ValidationError

SERVER = "devbrain"
OWNED = "Managed by DevBrain"
SKILLS = ("memory-review", "recall", "remember", "session-summary")
HOOK_TIMEOUT_SECONDS = 10
_HOOK_ARGUMENTS = "hook session-start"
_BLOCK_START = "# >>> devbrain (managed) >>>"
_BLOCK_END = "# <<< devbrain (managed) <<<"
_BLOCK = re.compile(rf"\n*{re.escape(_BLOCK_START)}.*?{re.escape(_BLOCK_END)}\n?", re.S)

Json = dict[str, Any]


@dataclass(frozen=True, slots=True)
class JsonFile:
    path: str
    add: Callable[[Json], None]
    drop: Callable[[Json], None]

    def install(self, text: str | None) -> str:
        data = self._load(text)
        self.drop(data)
        self.add(data)
        return _dump(data, text)

    def remove(self, text: str | None) -> str | None:
        if text is None:
            return None
        data = self._load(text)
        before = deepcopy(data)
        self.drop(data)
        if data == before:
            return text
        return _dump(data, text) if data else None

    def _load(self, text: str | None) -> Json:
        try:
            data = json.loads(text) if text and text.strip() else {}
        except json.JSONDecodeError as error:
            raise ValidationError(
                f"{self.path} is not valid JSON ({error}); fix it first"
            ) from error
        if not isinstance(data, dict):
            raise ValidationError(f"{self.path} does not hold a JSON object")
        return data


@dataclass(frozen=True, slots=True)
class TomlBlock:
    """Adds a marked block at the end, so comments and formatting survive."""

    path: str
    body: str

    def install(self, text: str | None) -> str:
        rest = self.remove(text) or ""
        block = f"{_BLOCK_START}\n{self.body}{_BLOCK_END}\n"
        result = f"{rest.rstrip()}\n\n{block}" if rest.strip() else block
        try:
            tomllib.loads(result)
        except tomllib.TOMLDecodeError as error:
            raise ValidationError(
                f"cannot add {SERVER} to {self.path} ({error}); "
                "is the file valid, and is the server already defined there?"
            ) from error
        return result

    def remove(self, text: str | None) -> str | None:
        if text is None or _BLOCK_START not in text:
            return text
        rest = _BLOCK.sub("\n", text).strip("\n")
        return rest + "\n" if rest.strip() else None


@dataclass(frozen=True, slots=True)
class OwnedFile:
    """A file that belongs to DevBrain as a whole. Files of others are never replaced."""

    path: str
    text: str

    def install(self, text: str | None) -> str:
        if text is not None and OWNED not in text:
            raise ValidationError(f"{self.path} already exists and is not from DevBrain")
        return self.text

    def remove(self, text: str | None) -> str | None:
        return None if text is None or OWNED in text else text


def mcp_servers_file(path: str, server: Json) -> JsonFile:
    def add(data: Json) -> None:
        _child(data, "mcpServers", dict, path)[SERVER] = server

    def drop(data: Json) -> None:
        servers = data.get("mcpServers")
        if isinstance(servers, dict) and servers.pop(SERVER, None) is not None and not servers:
            del data["mcpServers"]

    return JsonFile(path, add, drop)


def session_hook_file(path: str, launch: Launch) -> JsonFile:
    """Claude Code and Codex share this format: event, then groups, then handlers."""
    handler = {
        "type": "command",
        "command": f"{shlex.join((launch.command, *launch.options))} {_HOOK_ARGUMENTS}",
        "timeout": HOOK_TIMEOUT_SECONDS,
    }

    def add(data: Json) -> None:
        hooks = _child(data, "hooks", dict, path)
        _child(hooks, "SessionStart", list, path).append({"hooks": [handler]})

    def drop(data: Json) -> None:
        hooks = data.get("hooks")
        groups = hooks.get("SessionStart") if isinstance(hooks, dict) else None
        if not isinstance(hooks, dict) or not isinstance(groups, list):
            return
        kept = []
        for group in groups:
            handlers = group.get("hooks") if isinstance(group, dict) else None
            if not isinstance(handlers, list) or not any(map(_is_ours, handlers)):
                kept.append(group)
            elif others := [item for item in handlers if not _is_ours(item)]:
                kept.append(group | {"hooks": others})
        if kept == groups:
            return
        if kept:
            hooks["SessionStart"] = kept
        else:
            del hooks["SessionStart"]
            if not hooks:
                del data["hooks"]

    return JsonFile(path, add, drop)


def skill_files(folder: str) -> list[ManagedFile]:
    source = files("devbrain.integrations") / "skills"
    return [
        OwnedFile(f"{folder}/{name}/SKILL.md", (source / name / "SKILL.md").read_text("utf-8"))
        for name in SKILLS
    ]


def skill_text(name: str) -> str:
    """The instructions of a skill, without its header."""
    source = files("devbrain.integrations") / "skills" / name / "SKILL.md"
    return source.read_text("utf-8").split("-->", 1)[1].strip()


def _is_ours(handler: Any) -> bool:
    command = handler.get("command") if isinstance(handler, dict) else None
    return isinstance(command, str) and "devbrain" in command and command.endswith(_HOOK_ARGUMENTS)


def _child[T: (Json, list[Any])](data: Json, key: str, kind: type[T], path: str) -> T:
    child = data.setdefault(key, kind())
    if not isinstance(child, kind):
        raise ValidationError(f'"{key}" in {path} has an unexpected type')
    return child


def _dump(data: Json, like: str | None) -> str:
    """Keep the indentation of the existing file."""
    found = re.search(r"^([ \t]+)\S", like or "", re.M)
    return json.dumps(data, ensure_ascii=False, indent=found[1] if found else 2) + "\n"
