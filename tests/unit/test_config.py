from pathlib import Path

import pytest

from devbrain.config import Config, load_config
from devbrain.domain.errors import ValidationError


def test_project_settings_override_global_ones(tmp_path: Path) -> None:
    first, second = tmp_path / "a.toml", tmp_path / "b.toml"
    first.write_text(
        '[worker]\ninterval_minutes = 5\nbranches = ["trunk"]\n[retrieval]\ntrust = 1\n'
    )
    second.write_text("[worker]\ninterval_minutes = 10\n")
    config = load_config([first, second, tmp_path / "missing.toml"])
    assert (config.worker.interval_minutes, config.worker.branches) == (10, ("trunk",))
    assert config.retrieval.trust == 1.0
    assert load_config([]) == Config()


@pytest.mark.parametrize(
    "text",
    [
        "broken",
        "top = 1",
        "[unknown]",
        "[worker]\nunknown = 1",
        '[worker]\nenabled = "yes"',
        "[worker]\ninterval_minutes = 0",
        "[worker]\ninterval_minutes = true",
        "[worker]\nbranches = [1]",
        "[retrieval]\ntrust = 2",
    ],
)
def test_mistakes_are_reported_with_the_file(tmp_path: Path, text: str) -> None:
    file = tmp_path / "config.toml"
    file.write_text(text)
    with pytest.raises(ValidationError, match=r"config\.toml"):
        load_config([file])
