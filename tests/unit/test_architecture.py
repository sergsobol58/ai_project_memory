import ast
from pathlib import Path

import pytest

import devbrain

ROOT = Path(devbrain.__file__).parent
FORBIDDEN = {
    "domain": (
        "devbrain.application",
        "devbrain.integrations",
        "devbrain.infrastructure",
        "devbrain.presentation",
        "devbrain.evaluation",
    ),
    "integrations": (
        "devbrain.infrastructure",
        "devbrain.presentation",
        "devbrain.bootstrap",
        "devbrain.evaluation",
    ),
    "application": (
        "devbrain.integrations",
        "devbrain.infrastructure",
        "devbrain.presentation",
        "devbrain.bootstrap",
        "devbrain.evaluation",
    ),
    "infrastructure": ("devbrain.presentation", "devbrain.bootstrap", "devbrain.evaluation"),
}


def imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_dependencies_point_inwards(layer: str) -> None:
    for path in (ROOT / layer).rglob("*.py"):
        for name in imports(path):
            assert not name.startswith(FORBIDDEN[layer]), f"{path.name} imports {name}"
            if layer != "infrastructure":
                assert not name.startswith(("mcp", "typer", "sqlite3", "pydantic")), path.name
