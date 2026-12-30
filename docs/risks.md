# Risks

| Risk | Mitigation |
|---|---|
| Memory poisoning or prompt injection through stored text | Untrusted-data label on every retrieval, provenance, agents cannot verify |
| A secret is stored | Redaction before writing; patterns cannot catch everything, documented as a limit |
| Ukrainian inflection lowers keyword recall | Prefix queries now, embeddings in Phase 2 |
| Intel macOS is losing ML wheels | Embeddings optional, lexical fallback |
| `sqlite-vec` is pre-1.0 | Behind a port; vectors can be rebuilt from text |
| Settings in a cloned repository are untrusted | They can only switch local work on or off and pick files inside the project |
| Agent hook formats change | Isolated adapters, tolerant parsing, hooks never block |
| Too many MCP tools waste tokens | Compact default set, advanced profile later |
| A repository is moved, so identity changes | `devbrain init --link <project-id>` |
| Token counts are approximate | Conservative estimate and an explicit warning |
