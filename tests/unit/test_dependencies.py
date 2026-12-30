import json
import logging
from pathlib import Path

import pytest

from devbrain.infrastructure.dependencies import LockedDependencies
from devbrain.infrastructure.files import LocalProjectFiles

UV = """
[[package]]
name = "app"
source = { editable = "." }
dependencies = [{ name = "Typed_Lib" }]
[package.optional-dependencies]
extra = [{ name = "fast" }]
[package.dev-dependencies]
dev = [{ name = "pytest" }]
[[package]]
name = "typed_lib"
version = "0.0.1"
source = { registry = "https://example.invalid" }
[[package]]
name = "Typed_Lib"
version = "2.1"
source = { registry = "https://example.invalid" }
[[package]]
name = "fast"
version = "1.0"
source = { registry = "https://example.invalid" }
[[package]]
name = "pytest"
version = "9.0"
source = { registry = "https://example.invalid" }
[[package]]
name = "indirect"
version = "3.0"
source = { registry = "https://example.invalid" }
"""
CARGO = """
version = 4
[[package]]
name = "app"
version = "0.1.0"
dependencies = ["serde 1.0.200", "tokio"]
[[package]]
name = "serde"
version = "1.0.200"
source = "registry+https://example.invalid"
[[package]]
name = "tokio"
version = "1.40.0"
source = "registry+https://example.invalid"
[[package]]
name = "mio"
version = "1.0.0"
source = "registry+https://example.invalid"
"""
NPM = json.dumps(
    {
        "packages": {
            "": {"dependencies": {"@tanstack/query": "^5"}, "devDependencies": {"zod": "^3"}},
            "node_modules/@tanstack/query": {"version": "5.1.0"},
            "node_modules/zod": {"version": "3.23.0"},
            "node_modules/indirect": {"version": "1.0.0"},
        }
    }
)
SWIFT_1 = json.dumps(
    {"object": {"pins": [{"package": "FlowStacks", "state": {"version": "0.4.1"}}]}}
)
SWIFT_3 = json.dumps(
    {
        "pins": [
            {"identity": "nuke", "state": {"version": "12.0.0"}},
            {"identity": "branch-only", "state": {"branch": "main", "version": None}},
        ]
    }
)
PODS = """PODS:
  - Alamofire (5.8.1)
  - Firebase/Core (10.2.0):
    - FirebaseCore (= 10.2.0)
  - FirebaseCore (10.2.0)

DEPENDENCIES:
  - Alamofire (~> 5.8)
  - Firebase/Core

SPEC REPOS:
  trunk:
    - Alamofire
"""


@pytest.mark.parametrize(
    ("path", "text", "expected"),
    [
        ("uv.lock", UV, {"typed-lib": "2.1", "fast": "1.0", "pytest": "9.0"}),
        ("Cargo.lock", CARGO, {"serde": "1.0.200", "tokio": "1.40.0"}),
        ("package-lock.json", NPM, {"@tanstack/query": "5.1.0", "zod": "3.23.0"}),
        ("Package.resolved", SWIFT_1, {"flowstacks": "0.4.1"}),
        (
            "App.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved",
            SWIFT_3,
            {"nuke": "12.0.0"},
        ),
        ("Podfile.lock", PODS, {"alamofire": "5.8.1", "firebase": "10.2.0"}),
    ],
)
def test_direct_dependencies_are_read(
    tmp_path: Path, path: str, text: str, expected: dict[str, str]
) -> None:
    file = tmp_path / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    assert LockedDependencies(LocalProjectFiles(tmp_path)).versions() == expected


@pytest.mark.parametrize("name", ["uv.lock", "package-lock.json", "Package.resolved"])
def test_broken_files_are_reported_and_skipped(
    tmp_path: Path, name: str, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / name).write_text("<<<<<<< HEAD\n")
    (tmp_path / "Podfile.lock").write_text(PODS)
    with caplog.at_level(logging.WARNING):
        versions = LockedDependencies(LocalProjectFiles(tmp_path)).versions()
    assert versions == {"alamofire": "5.8.1", "firebase": "10.2.0"}
    assert name in caplog.text
