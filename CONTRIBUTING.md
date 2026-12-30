# Contributing

```bash
uv sync                          # Python 3.12 or newer; 3.12 or 3.13 on Intel Macs
uv run ruff format
uv run ruff check
uv run mypy
uv run pytest -n 4
```

CI runs the same checks on Linux and macOS, installs the wheel without extras, and looks for known
vulnerabilities in the locked dependencies.

- Read [Architecture](docs/architecture.md) first. Dependencies point inwards, and a test enforces it.
- Tests use temporary folders and never the real `~/.devbrain`. Build credential-shaped test data
  at run time, so that no scanner finds it in the source.
- Never edit a released migration; add the next numbered file.
- Record notable choices in [Technical decisions](docs/technical-decisions.md).
- After changing a command, regenerate its reference:
  `uv run typer devbrain.presentation.cli utils docs --name devbrain --output docs/cli.md`
- Change retrieval or review rules only with a `devbrain eval` run before and after, and say which
  part of the dataset you looked at while changing them.
