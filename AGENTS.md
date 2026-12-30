# Working on DevBrain

- Read `docs/architecture.md` first, `TASKS.md` for progress, `docs/next-steps.md` to continue.
- Dependencies point inwards: `domain` <- `application` <- `infrastructure`, `presentation`.
  Only `bootstrap.py` wires them. `tests/unit/test_architecture.py` enforces this.
- Checks: `uv run ruff format`, `uv run ruff check`, `uv run mypy`, `uv run pytest -n 4`.
- Never edit a released migration; add the next numbered file.
- Tests must not touch the real `~/.devbrain`. Build credential-shaped test data at run time.
- Do not commit, push or publish without the user's explicit authorization.
- Code and documentation are in English. Record notable choices in `docs/technical-decisions.md`.
