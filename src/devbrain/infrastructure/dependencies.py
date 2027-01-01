"""Reads the locked versions of direct dependencies. Files are parsed, never executed."""

import json
import logging
import re
import tomllib
from collections.abc import Callable, Mapping
from pathlib import PurePosixPath
from typing import Any

from devbrain.infrastructure.files import LocalProjectFiles

_LOG = logging.getLogger(__name__)
_POD = re.compile(r'^  - "?([^\s/"(]+)(?:/[^\s"(]+)? \(([^)]+)\)', re.MULTILINE)
_DIRECT_POD = re.compile(r'^  - "?([^\s/"(]+)', re.MULTILINE)


class LockedDependencies:
    def __init__(self, files: LocalProjectFiles) -> None:
        self._files = files

    def versions(self) -> Mapping[str, str]:
        found: dict[str, str] = {}
        for path in self._files.find(_PATTERNS):
            text = self._files.read(path)
            if text is None:
                continue
            try:
                found |= _READERS[PurePosixPath(path).name](text)
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                # For example a merge conflict. Saving a memory must still work.
                _LOG.warning("cannot read the versions in %s: %s", path, error)
        return {name.lower().replace("_", "-"): version for name, version in found.items()}


def _toml_lock(text: str) -> dict[str, str]:
    """uv.lock and Cargo.lock: the packages of the project itself name what they need."""
    packages = tomllib.loads(text).get("package", [])
    versions = {item["name"]: item["version"] for item in packages if "version" in item}
    direct: set[str] = set()
    for item in packages:
        source = item.get("source", {"virtual": "."})
        if isinstance(source, dict) and source.keys() & {"editable", "virtual", "directory"}:
            groups = [item.get("dependencies", [])]
            for key in ("optional-dependencies", "dev-dependencies"):
                groups += item.get(key, {}).values()
            for need in (need for group in groups for need in group):
                direct.add(need["name"] if isinstance(need, dict) else need.split()[0])
    return {name: versions[name] for name in direct if name in versions}


def _npm(text: str) -> dict[str, str]:
    packages = json.loads(text).get("packages", {})
    root: dict[str, Any] = packages.get("", {})
    direct = {*root.get("dependencies", {}), *root.get("devDependencies", {})}
    paths = {name: packages.get(f"node_modules/{name}", {}) for name in direct}
    return {name: item["version"] for name, item in paths.items() if "version" in item}


def _swift(text: str) -> dict[str, str]:
    data = json.loads(text)
    pins = data["pins"] if "pins" in data else data["object"]["pins"]
    versions = {pin.get("identity") or pin["package"]: pin["state"].get("version") for pin in pins}
    return {name: version for name, version in versions.items() if version}


def _pods(text: str) -> dict[str, str]:
    installed, _, rest = text.partition("\nDEPENDENCIES:\n")
    direct = set(_DIRECT_POD.findall(rest.partition("\n\n")[0]))
    return {name: version for name, version in _POD.findall(installed) if name in direct}


_READERS: Mapping[str, Callable[[str], dict[str, str]]] = {
    "uv.lock": _toml_lock,
    "Cargo.lock": _toml_lock,
    "package-lock.json": _npm,
    "Package.resolved": _swift,
    "Podfile.lock": _pods,
}
_PATTERNS = (
    *_READERS,
    "*.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved",
    "*.xcworkspace/xcshareddata/swiftpm/Package.resolved",
)
