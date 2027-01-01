# Examples

Each starts in the project folder after `devbrain init` and
`devbrain integrations install claude`.

## SwiftUI application

```bash
devbrain remember "Use FlowStacks for navigation" --type decision \
  --reason "The app already uses coordinators" \
  --file App/AppCoordinator.swift --symbol AppCoordinator
devbrain remember "The minimum iOS version is 16" --type constraint
devbrain remember "NavigationStack was rejected: deep links broke the coordinators" \
  --type rejected_solution
devbrain context "Implement deferred deep links" --file App/AppCoordinator.swift
```

If `AppCoordinator` disappears from that file, `devbrain stale --check` marks the decision.

## Python backend

```bash
devbrain remember "Services never import from the api package" --type architecture
devbrain remember "Migrations run before deployment, never at startup" --type constraint \
  --reason "Two instances once migrated at the same time"
devbrain extract docs/architecture.md        # preview what a document holds
devbrain recall "migrations"
```

Let the worker read changed documents, in `.devbrain/config.toml`:

```toml
[memory]
auto_extract = true
documents = ["README.md", "docs/adr/*.md"]

[worker]
enabled = true
```

## TypeScript application

```bash
devbrain remember "Prices are integers in cents" --type constraint --file src/money.ts
devbrain remember "Use Zod to validate API responses" --type decision
devbrain remember "Avoid Zod in the checkout bundle"      # reported as a possible conflict
devbrain conflicts
```

## Moving to another computer

```bash
devbrain export -o memory.json               # on the old one
devbrain import memory.json --trust          # on the new one, after devbrain init
```

Leave `--trust` out for a file from someone else: its memories then wait for your review.
