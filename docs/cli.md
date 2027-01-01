# `devbrain`

Local project memory for AI coding agents.

**Usage**:

```console
$ devbrain [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `-C, --project-dir <path>`: Work as if started here.  [default: .]
* `--home <path>`: Where all data lives. Default: ~/.devbrain  [env var: DEVBRAIN_HOME]
* `--json`: Print JSON.
* `-q, --quiet`: Print only results.
* `--verbose`: Print details and error traces to stderr.
* `--non-interactive`: Never ask questions.
* `--install-completion`: Install completion for the current shell.
* `--show-completion`: Show completion for the current shell, to copy it or customize the installation.
* `--help`: Show this message and exit.

**Commands**:

* `review`: Go through unconfirmed memories one by...
* `hook`: Called by agents: prints project context...
* `scan`: Read changed project documents and save...
* `worker`: Keep memory up to date in the background...
* `jobs`: Show recent background work.
* `config`: Show the settings in effect and where they...
* `backup`: Copy the whole memory of this project,...
* `restore`: Replace the memory of this project by a...
* `export`: Write current and archived memories,...
* `reindex`: Rebuild the search indexes from the stored...
* `stats`: Count memories by status and type.
* `doctor`: Check the installation and the memory of...
* `cleanup`: Apply the retention rules of the global...
* `import`: Add memories from a JSON export.
* `eval`: Measure retrieval and review on a bundled...
* `init`: Create the memory of this project.
* `status`: Show the current project and how many...
* `serve`: Run the MCP server over stdio.
* `index`: Prepare semantic search: embed all current...
* `remember`: Save knowledge.
* `search`: Search current memories.
* `recall`: Show what is known about a topic, with...
* `context`: Print the project context an agent would...
* `list`: List memories; current ones unless...
* `show`: Show one memory in full.
* `update`: Change a memory.
* `verify`: Confirm that a memory is correct and current.
* `archive`: Take a memory out of normal retrieval.
* `delete`: Delete a memory.
* `conflicts`: List memories that seem to contradict each...
* `duplicates`: List memories that say nearly the same.
* `supersede`: Replace a memory by a newer one.
* `merge`: Add what a duplicate knows to another...
* `link`: Record a relationship between two memories.
* `stale`: List possibly outdated memories and why...
* `extract`: Find knowledge in documents and commits.
* `integrations`: Connect coding agents to this project.

## `devbrain review`

Go through unconfirmed memories one by one: verify, archive or skip each.

Stale memories come first, then unverified active ones, then candidates. Session summaries
are left out unless you ask with `--type episodic`. Without a terminal, and with --json,
this only lists what waits.

**Usage**:

```console
$ devbrain review [OPTIONS]
```

**Options**:

* `-t, --type <list[project|architecture|decision|constraint|semantic|episodic|procedure|error|preference|rejected_solution]>`
* `--help`: Show this message and exit.

## `devbrain hook`

Called by agents: prints project context for a new session. Never fails the agent.

**Usage**:

```console
$ devbrain hook [OPTIONS] {event}
```

**Arguments**:

* `event <session-start>`: [required]

**Options**:

* `--help`: Show this message and exit.

## `devbrain scan`

Read changed project documents and save what they hold as candidates.

**Usage**:

```console
$ devbrain scan [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain worker`

Keep memory up to date in the background until stopped.

**Usage**:

```console
$ devbrain worker [OPTIONS]
```

**Options**:

* `--once / --no-once`: Do all work now and exit, for cron.  [default: no-once]
* `--help`: Show this message and exit.

## `devbrain jobs`

Show recent background work.

**Usage**:

```console
$ devbrain jobs [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain config`

Show the settings in effect and where they come from.

**Usage**:

```console
$ devbrain config [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain backup`

Copy the whole memory of this project, with history, to one file.

**Usage**:

```console
$ devbrain backup [OPTIONS]
```

**Options**:

* `-o, --output <path>`: Default: the backups folder.
* `--help`: Show this message and exit.

## `devbrain restore`

Replace the memory of this project by a backup. The present state is saved first.

**Usage**:

```console
$ devbrain restore [OPTIONS] {file}
```

**Arguments**:

* `file <path>`: [required]

**Options**:

* `-y, --yes`
* `--help`: Show this message and exit.

## `devbrain export`

Write current and archived memories, without history, as JSON or Markdown.

**Usage**:

```console
$ devbrain export [OPTIONS]
```

**Options**:

* `--format <json|markdown>`: [default: json]
* `-o, --output <path>`: Default: print.
* `--help`: Show this message and exit.

## `devbrain reindex`

Rebuild the search indexes from the stored memories.

**Usage**:

```console
$ devbrain reindex [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain stats`

Count memories by status and type.

**Usage**:

```console
$ devbrain stats [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain doctor`

Check the installation and the memory of this project.

**Usage**:

```console
$ devbrain doctor [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain cleanup`

Apply the retention rules of the global settings file. All are off by default.

**Usage**:

```console
$ devbrain cleanup [OPTIONS]
```

**Options**:

* `-y, --yes`
* `--help`: Show this message and exit.

## `devbrain import`

Add memories from a JSON export. They wait for review unless --trust is given.

**Usage**:

```console
$ devbrain import [OPTIONS] {file}
```

**Arguments**:

* `file <path>`: [required]

**Options**:

* `--trust`: Keep verified and active states: for your own export.
* `--help`: Show this message and exit.

## `devbrain eval`

Measure retrieval and review on a bundled dataset, in a temporary folder.

**Usage**:

```console
$ devbrain eval [OPTIONS]
```

**Options**:

* `--format <json|markdown>`: [default: markdown]
* `--scale <int range>`: Memories in the latency test.  [default: 1000; 100&lt;=x&lt;=100000]
* `--help`: Show this message and exit.

## `devbrain init`

Create the memory of this project. Writes nothing into the repository.

**Usage**:

```console
$ devbrain init [OPTIONS]
```

**Options**:

* `--name <str>`: Project name.
* `--link <str>`: Use the memory of this project ID (moved repository).
* `--help`: Show this message and exit.

## `devbrain status`

Show the current project and how many memories it has.

**Usage**:

```console
$ devbrain status [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain serve`

Run the MCP server over stdio.

**Usage**:

```console
$ devbrain serve [OPTIONS]
```

**Options**:

* `--advanced / --no-advanced`: Also offer review tools.  [default: no-advanced]
* `--help`: Show this message and exit.

## `devbrain index`

Prepare semantic search: embed all current memories locally.

**Usage**:

```console
$ devbrain index [OPTIONS]
```

**Options**:

* `--download / --no-download`: Allow downloading the model (about 240 MB) once.  [default: no-download]
* `--help`: Show this message and exit.

## `devbrain remember`

Save knowledge. It is stored as verified unless --source says otherwise.

**Usage**:

```console
$ devbrain remember [OPTIONS] {content}
```

**Arguments**:

* `content <str>`: What to remember.  [required]

**Options**:

* `--title <str>`: Default: start of the content.
* `-t, --type <project|architecture|decision|constraint|semantic|episodic|procedure|error|preference|rejected_solution>`: [default: semantic]
* `--reason <str>`
* `--scope <str>`
* `--tag <list[str]>`
* `--file <list[str]>`
* `--symbol <list[str]>`
* `--source <user_confirmed|project_documentation|source_derived|agent_generated|unverified_assumption>`: [default: user_confirmed]
* `--reference <str>`: Commit, path or URL.
* `--importance <float range>`: [default: 0.5; 0&lt;=x&lt;=1]
* `--expires <%Y-%m-%d>`: From this day on the memory needs a new check.
* `--help`: Show this message and exit.

## `devbrain search`

Search current memories.

**Usage**:

```console
$ devbrain search [OPTIONS] {query}
```

**Arguments**:

* `query <str>`: [required]

**Options**:

* `-t, --type <list[project|architecture|decision|constraint|semantic|episodic|procedure|error|preference|rejected_solution]>`
* `--tag <list[str]>`
* `--limit <int range>`: [default: 10; 1&lt;=x&lt;=100]
* `--strategy <keyword|semantic|hybrid>`: Semantic and hybrid load a model, which takes seconds.  [default: keyword]
* `--explain / --no-explain`: Show score parts (with --json).  [default: no-explain]
* `--help`: Show this message and exit.

## `devbrain recall`

Show what is known about a topic, with content and sources.

**Usage**:

```console
$ devbrain recall [OPTIONS] {topic}
```

**Arguments**:

* `topic <str>`: [required]

**Options**:

* `--help`: Show this message and exit.

## `devbrain context`

Print the project context an agent would get for a task.

**Usage**:

```console
$ devbrain context [OPTIONS] {task}
```

**Arguments**:

* `task <str>`: [required]

**Options**:

* `--budget <int>`: Token budget.  [default: 4000]
* `--file <list[str]>`
* `--symbol <list[str]>`
* `--help`: Show this message and exit.

## `devbrain list`

List memories; current ones unless --status is given.

**Usage**:

```console
$ devbrain list [OPTIONS]
```

**Options**:

* `-t, --type <list[project|architecture|decision|constraint|semantic|episodic|procedure|error|preference|rejected_solution]>`
* `--status <list[candidate|active|stale|superseded|archived|deleted]>`
* `--scope <str>`
* `--limit <int range>`: [default: 20; 1&lt;=x&lt;=100]
* `--help`: Show this message and exit.

## `devbrain show`

Show one memory in full.

**Usage**:

```console
$ devbrain show [OPTIONS] {memory_id}
```

**Arguments**:

* `memory_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]

**Options**:

* `--history / --no-history`: Include earlier versions.  [default: no-history]
* `--help`: Show this message and exit.

## `devbrain update`

Change a memory. It has to be verified again afterwards.

**Usage**:

```console
$ devbrain update [OPTIONS] {memory_id}
```

**Arguments**:

* `memory_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]

**Options**:

* `--title <str>`
* `--content <str>`
* `--reason <str>`
* `--scope <str>`
* `--tag <list[str]>`: Replaces all tags.
* `--importance <float range>`: [0&lt;=x&lt;=1]
* `--expires <%Y-%m-%d>`: From this day on the memory needs a new check.
* `-y, --yes`
* `--help`: Show this message and exit.

## `devbrain verify`

Confirm that a memory is correct and current.

**Usage**:

```console
$ devbrain verify [OPTIONS] {memory_id}
```

**Arguments**:

* `memory_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]

**Options**:

* `--help`: Show this message and exit.

## `devbrain archive`

Take a memory out of normal retrieval.

**Usage**:

```console
$ devbrain archive [OPTIONS] {memory_id}
```

**Arguments**:

* `memory_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]

**Options**:

* `-y, --yes`
* `--help`: Show this message and exit.

## `devbrain delete`

Delete a memory. History is kept unless --permanent is given.

**Usage**:

```console
$ devbrain delete [OPTIONS] {memory_id}
```

**Arguments**:

* `memory_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]

**Options**:

* `--permanent / --no-permanent`: Erase it with its history.  [default: no-permanent]
* `-y, --yes`
* `--help`: Show this message and exit.

## `devbrain conflicts`

List memories that seem to contradict each other.

**Usage**:

```console
$ devbrain conflicts [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain duplicates`

List memories that say nearly the same.

**Usage**:

```console
$ devbrain duplicates [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

## `devbrain supersede`

Replace a memory by a newer one. Both are kept.

**Usage**:

```console
$ devbrain supersede [OPTIONS] {old_id} {new_id}
```

**Arguments**:

* `old_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]
* `new_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]

**Options**:

* `-y, --yes`
* `--help`: Show this message and exit.

## `devbrain merge`

Add what a duplicate knows to another memory, and mark the duplicate as superseded.

**Usage**:

```console
$ devbrain merge [OPTIONS] {kept_id} {duplicate_id}
```

**Arguments**:

* `kept_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]
* `duplicate_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]

**Options**:

* `-y, --yes`
* `--help`: Show this message and exit.

## `devbrain link`

Record a relationship between two memories.

**Usage**:

```console
$ devbrain link [OPTIONS] {source_id} {relationship} {target_id}
```

**Arguments**:

* `source_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]
* `relationship <related_to|depends_on|contradicts|supersedes|explains|caused_by|resolved_by|applies_to|derived_from>`: [required]
* `target_id <str>`: An ID, or its first characters: at least 4, and only one may fit.  [required]

**Options**:

* `--help`: Show this message and exit.

## `devbrain stale`

List possibly outdated memories and why they are.

**Usage**:

```console
$ devbrain stale [OPTIONS]
```

**Options**:

* `--check / --no-check`: First check related files, dependency versions and expiry dates.  [default: no-check]
* `--help`: Show this message and exit.

## `devbrain extract`

Find knowledge in documents and commits.

Known headings, ADRs, `@devbrain type: text` notes, and commit lines such as `Decision: ...`.

**Usage**:

```console
$ devbrain extract [OPTIONS] [files]...
```

**Arguments**:

* `files... <list[Path]>`: Markdown or source files.

**Options**:

* `--commits <int range>`: Also read this many of the latest commits.  [default: 0; 0&lt;=x&lt;=500]
* `--save / --no-save`: Save the candidates instead of a preview.  [default: no-save]
* `--help`: Show this message and exit.

## `devbrain integrations`

Connect coding agents to this project.

**Usage**:

```console
$ devbrain integrations [OPTIONS] COMMAND [ARGS]...
```

**Options**:

* `--help`: Show this message and exit.

**Commands**:

* `list`: Show which agents are connected to this...
* `install`: Connect an agent through settings files of...
* `uninstall`: Undo `install`.

### `devbrain integrations list`

Show which agents are connected to this project.

**Usage**:

```console
$ devbrain integrations list [OPTIONS]
```

**Options**:

* `--help`: Show this message and exit.

### `devbrain integrations install`

Connect an agent through settings files of this project only.

**Usage**:

```console
$ devbrain integrations install [OPTIONS] {agent}
```

**Arguments**:

* `agent <str>`: claude, codex, cursor  [required]

**Options**:

* `--skills / --no-skills`: Also add the skills.  [default: skills]
* `--dry-run`: Only show the changes.
* `-y, --yes`: Do not ask.
* `--help`: Show this message and exit.

### `devbrain integrations uninstall`

Undo `install`. The memory itself is kept.

**Usage**:

```console
$ devbrain integrations uninstall [OPTIONS] {agent}
```

**Arguments**:

* `agent <str>`: claude, codex, cursor  [required]

**Options**:

* `--dry-run`: Only show the changes.
* `-y, --yes`: Do not ask.
* `--help`: Show this message and exit.
