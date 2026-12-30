# Release checklist

Publishing needs the owner's decision each time; nothing in CI publishes.

- [ ] All checks pass on the commit to be released
- [ ] `devbrain eval --scale 10000` shows no regression against [Evaluation](evaluation.md)
- [ ] New migrations: a database of the previous release opens, and its backup restores
- [ ] `docs/cli.md` is regenerated; README commands were run as written
- [ ] The wheel installs without extras, and with `embeddings`
- [ ] A real session with each supported agent; results are in [Integrations](integrations.md)
- [ ] `pip-audit` is clean, and ignored advisories in [Security](security.md) are still justified
- [ ] Version in `pyproject.toml`, `CHANGELOG.md` section with a date, matching tag
- [ ] A license is chosen (the repository has none yet)
