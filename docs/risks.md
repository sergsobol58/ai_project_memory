# Risks

| Risk | Mitigation |
|---|---|
| Memory poisoning or prompt injection through stored text | Untrusted-data label on every retrieval, provenance, agents cannot verify |
| A secret is stored | Redaction before writing; patterns cannot catch everything, documented as a limit |
| Ukrainian inflection lowers keyword recall | Prefix queries now, embeddings in Phase 2 |
| Intel macOS is losing ML wheels | Embeddings optional, lexical fallback |
| `sqlite-vec` is pre-1.0 | Behind a port; vectors can be rebuilt from text |
| Settings in a cloned repository are untrusted | They can only switch local work on or off and pick files inside the project |
| An export or backup comes from someone else | Imports wait for review unless trusted; backups of other projects are refused |
| Git settings of a cloned repository start programs | They are overridden, and network access of Git is off |
| Agent hook formats change | Isolated adapters, tolerant parsing, hooks never block |
| Too many MCP tools waste tokens | Compact default set, advanced profile later |
| A repository is moved, so identity changes | `devbrain init --link <project-id>` |
| Token counts are approximate | Conservative estimate and an explicit warning |
