# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.16.0] - 2026-12-10

### Added

- `towit list --since YYYY-MM-DD` shows only conversations that started on or after that date. It combines with `--folder`, `--topic` and `--keyword`, and conversations without a start date are left out.
- `towit search --limit N` caps the number of text-only results (default 50). Metadata matches are never capped. `towit search --file` honors it too.

## [0.15.1] - 2026-12-01

### Changed

- The README and SECURITY.md now say that plain `towit export` output (Markdown or JSON, without `--summarize`) is the original transcript and is not redacted, and point to `towit show --format json` (with `--redact`) for archived text.

### Fixed

- `towit resume` now finds `claude` before it changes into the session's directory, so a relative `PATH` entry (such as `.`) cannot run a `claude` file from that directory. A missing `claude` now gives a clear error instead of a traceback.

## [0.15.0] - 2026-11-30

### Added

- `towit restore <session-id>` starts a new Claude session seeded from the archive, for a session whose transcript Claude Code has purged (`towit resume` cannot continue it). The launch prompt holds only the session id, the `towit show` commands to run and a reminder that archived text is untrusted; the new session reads the archive itself. By default the last 20 messages are selected; `--last N`, `--full` (`--yes` confirms a very large one), `--shallow` (title and summary only) and `--match TERM` change that. It runs the current redaction rules over what the new session will read, reports what they would still mask by kind, and asks whether the new session should use `towit show --redact` (`--yes`, `--no-redact`).
- `towit show --summary` prints only the stored title and summary (no messages), redactable with `--redact`.
- `towit show --last N` shows only the last N messages, counted after `--role` and `--match` have filtered (not with `--around`). `towit show --redact` re-applies the current redaction rules, including `ingest.extra_patterns`, to the messages and the header it prints, without changing the stored rows.

### Fixed

- `towit resume` now checks for Claude's transcript before anything else. Before, a purged transcript was only caught when the working directory was also gone; with the directory still present it fell through to `claude --resume` and Claude's own "No conversation found". It now says the transcript is gone and, when the session is archived, how many messages towit still has and to start a new session from them with `towit restore <id>` or read them with `towit show <id> --role user`.

## [0.14.0] - 2026-11-23

### Added

- `towit search --file PATH` lists the conversations where the assistant edited a file whose path contains `PATH` (a name, a name prefix, a partial path or a directory, starting at a path component; case-insensitive, newest first). It matches only the `[Edit]`, `[Write]` and `[MultiEdit]` tool stubs, so prose that mentions the file and `[Read]` stubs are not hits. It replaces the search terms and works with `--repo`, `--folder` and `--format`. Closes #102.

### Changed

- The README and the Claude Code skill describe using the archive to verify past decisions, review a peer agent's work and coordinate across sessions in the same repo, and finding the session that opened a PR from its URL.

## [0.13.4] - 2026-11-17

### Changed

- The README and the Claude Code skill describe finding the session that edited a file (search its name, or the PR numbers from `git log`; tool stubs record edited paths) and resuming it to ask the original agent about its reasoning.

## [0.13.3] - 2026-11-16

### Changed

- `towit search` and `towit list` omit an empty Keywords column in text tables, leaving more room for titles and snippets.

### Fixed

- `towit search` and `towit list` tables stay aligned when a title, keyword or snippet contains CJK text or wide emoji: column sizing, truncation and padding now count terminal display cells instead of characters.

## [0.13.2] - 2026-11-16

### Added

- Bash and Zsh completion scripts in `completions/`, covering every subcommand, flag and fixed value (`--format`, `--role`, `--only`). Opt-in; see Shell completion in the README. A test fails when a flag is missing from them.

### Fixed

- `towit search` and `towit list` tables no longer overflow the terminal width: Title, Keywords and Snippet shrink to fit, and Keywords is dropped on narrow terminals (the ID is never truncated). Column widths shift slightly where they were already shrunk.
- `towit backfill` and `towit setup --full` no longer fail with an error when `~/.claude/projects` does not exist yet (a fresh Claude Code install); they print a note and exit 0. An explicit `--folder` that does not exist is still an error.

## [0.13.1] - 2026-11-15

### Changed

- The Claude Code skill now teaches Claude to verify "X with Y" questions: a search hit only means every term occurs somewhere in the session, so it checks each candidate with `towit show <id> --match X --match Y` (same message) before reporting, and no longer stops to ask for a narrower query while there are a handful of candidates to check. Run `towit setup --skill` after upgrading to pick up the new wording.

## [0.13.0] - 2026-11-15

### Added

- A Claude Code plugin, `towit`, served from this repo's marketplace (`to-wit`). Its skill teaches Claude to find, read and resume archived conversations with `towit search`, `show --around`, `show --role user --match` and `resume`, treats archived text as untrusted data, and never runs `forget`, `prune` or `implode` unless asked.
- `towit setup --skill` installs the plugin, pinned to the tag matching the installed version (rerun it after an upgrade to repin). It is opt-in and not part of `--full`. It runs `claude plugin ...` with towit's scoped environment plus `SSH_AUTH_SOCK`, the proxy variables and the CA bundle variables, which the marketplace's `git` clone may need.
- `towit doctor` reports whether the plugin is installed and warns when it is pinned to a different version than the CLI.
- `towit implode` removes the plugin and its marketplace, and warns instead of aborting if Claude Code cannot remove them.

## [0.12.0] - 2026-11-13

### Added

- `towit search --role user|assistant` matches message text only in messages of that role, so `--role user` finds your own prompt instead of an assistant reply or a `[Bash]` stub. Ranking, coverage, the Msg column and the snippet come from those messages; keyword, title, summary and topic matches are unaffected, and combining it with `--only metadata` is an error.
- `towit show --role user|assistant` prints only messages of that role (on its own, an outline of your prompts with their Msg numbers).
- `towit show --match TERM` prints only messages containing the term (literal, case- and diacritic-insensitive substring); repeat it to require every term in the same message. `--around` windows are counted by message number before `--role` and `--match` filter them, and an empty result prints `No messages match the given filters.` and exits 1.
- The JSON and CSV output of `search` is unchanged, and `show --format json` keeps the original message numbers.

### Fixed

- `towit show`, `search`, `list`, `export`, `stats`, `doctor` and `prune` no longer print a `BrokenPipeError` traceback when piped to a command that exits early, such as `head`; they exit quietly with status 141.
- `towit export --topic <name>` (without `--summarize`) no longer fails with `no folder recorded for session ...`; it now prints the transcripts of every conversation under the topic.

### Changed

- `towit search` now stems English words in message text (Porter), so "test" finds "tests" and "remove" finds "removed". Identifiers such as `towit_db.py` and `my-var` are still single tokens. The first command after upgrading rebuilds the search index automatically (a second or so for typical archives, longer for very large ones); no action is needed. Keyword, topic, title, and summary matching is unchanged, and `show --match` remains a literal substring filter. Stemming can over-match and is English only. An older towit keeps working on a migrated database.
- The `Turn` column of `towit search` table output is now `Msg`, because it holds the 0-based message number (a turn is a user and assistant exchange; this counts single messages). Anything that parses the table output should look for `Msg`. The `seq` keys in `--format json` and `--format csv` and in `towit show --format json` are unchanged.
- The help text and README now say that the Msg number is what `towit show --around` takes (`--around <msg>`, previously `<seq>`).

## [0.11.1] - 2026-11-12

### Changed

- `towit search` is about 25% faster on large archives when terms are common, because the per-term queries no longer sort their results or join `conversations` unless `--folder` or `--repo` needs it. Results and ranking are unchanged.
- The README and SECURITY.md now say that `--format csv` output is printed as stored, so a cell starting with `=`, `+`, `-` or `@` runs as a formula in a spreadsheet, and that an empty CSV result prints no header row. CSV output itself is unchanged.

## [0.11.0] - 2026-11-12

### Added

- `towit version` (also `towit --version` and `towit -v`) prints the installed version, and `towit doctor` reports it. It is read from a `VERSION` file that ships with the install.

## [0.10.0] - 2026-11-12

### Changed

- `towit search` matches a conversation when every term appears somewhere in its messages, not only in one message, and ranks conversations by terms covered, relevance, number of matching messages and recency. Searches with more than 8 distinct terms still need all terms in one message. Results that matched before keep their message, snippet and score, but the order, and which results make the 50-result text cap, can change.

## [0.9.6] - 2026-11-11

### Fixed

- `towit` no longer archives or sends to the LLM entries Claude Code marks as meta (such as the `<local-command-caveat>` text). Sessions archived earlier are cleaned the next time they are ingested (an archived session that ends with a meta entry is cleaned once it grows); `towit backfill` re-ingests every session.
- `towit teardown` and `towit implode` now print `Leftover database files deleted` instead of `Database deleted: <path>` when only leftover `-wal`, `-shm` or `-journal` files existed and the database file itself did not.
- A session's stored `folder` and `source_path` no longer depend on whether its transcript was reached through a symlinked directory: the hooks, the catch-up scan and backfill now record the same resolved location. Rows update the next time the session is ingested.

### Changed

- `towit search` ranks message hits without computing snippets for every matching message, and fetches summaries and fallback titles in batches instead of one query per result, so searches over a large archive do less work. Results, ordering and snippets are unchanged.

## [0.9.5] - 2026-11-11

### Fixed

- The `SessionStart` catch-up scan no longer advances its `last_catch_up` stamp when any transcript failed to archive, so the failed files are retried on the next scan instead of being skipped.
- `towit teardown` and `towit implode` now list and remove leftover `-wal`, `-shm` and `-journal` files even when the database file itself is already gone, instead of reporting that there is nothing to remove.
- Sessions the LLM skips as trivial (or whose analysis failed) are no longer re-sent to `claude -p` on every hook; they are analyzed again only after they grow by `reindex_delta` exchanges.
- `towit export --summarize` now passes `--no-session-persistence` to `claude -p`, so the summarization call no longer adds a session to Claude Code's own history.

## [0.9.4] - 2026-11-11

### Fixed

- The hook command written by `towit install-hook` now shell-quotes the interpreter and script paths, so a source install under a directory with a space (for example `~/My Projects/to-wit`) no longer registers hooks that silently do nothing. Paths without special characters, including Homebrew's, are written exactly as before. Re-run `towit install-hook` to repair hooks that were registered with an unquoted path. `TOWIT_PYTHON` may now contain spaces, and `towit doctor` reads quoted hook commands correctly.

## [0.9.3] - 2026-11-11

### Added

- Homebrew installation: `brew install chrisbloom7/tap/towit` (formula in the `chrisbloom7/homebrew-tap` repository). The README documents installing, upgrading, switching from a source install, and uninstalling with Homebrew.

### Fixed

- `errors.log` is now written next to the config file (the default is still `~/.towit/errors.log`) instead of always under `~/.towit`, so runs with `TOWIT_CONFIG_PATH` set (sandboxes, tests) no longer write to your real log. The log directory is derived from the config path alone, so logging keeps working when the config or database is broken.

## [0.9.2] - 2026-11-11

### Added

- `TOWIT_PYTHON`: an optional absolute path to the Python interpreter that `towit` runs its helpers with and that `towit install-hook` writes into the hook command (default `python3`). It exists for package managers such as Homebrew, whose wrapper can pin its own Python. An unusable value is ignored with a warning, and `towit doctor` now warns when a hook's absolute interpreter path no longer exists.

### Changed

- `towit implode` run from a Homebrew install no longer looks for a binary symlink: it removes the hooks and database, then tells you to run `brew uninstall towit`.
- `bin/towit` now fails with a message naming `TOWIT_PYTHON` when that variable points at a missing interpreter.

## [0.9.1] - 2026-11-11

### Fixed

- `towit install-hook` now repairs hooks whose command points at a script that has moved or been removed (for example after moving your clone), instead of reporting "already installed" and leaving them broken; it rewrites only To Wit's own hook commands in place. This is the fix `towit doctor` suggests for a stale hook path.
- When To Wit is installed under Homebrew's `Cellar`, `install-hook` writes the version-independent `opt/` path, so the hooks keep working after an upgrade.

## [0.9.0] - 2026-11-11

> This release changes existing behavior (the default scope of `search`, the default of `prune`, what `backfill` does, and which hook events are installed). To Wit is a 0.x project, so these behavior changes are made in a minor release rather than a major one. The notes under **Changed** and **Upgrading** explain how to get the old behavior back.

### Added

- **Full-text archive.** To Wit now stores the text of every user and assistant message (plus one-line tool-call stubs such as `[Bash] <description>` and truncated `[error]` results) in SQLite with FTS5, so conversations stay searchable after Claude Code deletes the transcript. Metadata generation by Claude is now optional enrichment, not a prerequisite for a conversation being found. Archiving is incremental and append-only, needs no API calls, and a message is capped at 50,000 characters.
- **Three hook events.** `towit install-hook` now registers `Stop`, `SessionEnd`, and `SessionStart` (matcher `startup`). `SessionEnd` captures the final state of a session; `SessionStart` runs a catch-up scan that archives (without any LLM calls) transcripts modified since the last scan, recovering sessions that ended without a hook. All work runs in a detached background process.
- `towit show <session-id> [--around <seq>] [--context <n>] [--format text|json]`: print archived messages (the **Turn** number in search results is the 0-based `seq`). Works after the transcript is gone.
- `towit forget <session-id> | --repo <path|name> | --folder <path> [--yes]`: permanently delete conversations (messages, FTS entries, topics, keywords) and tombstone the id so backfill, hooks, and the catch-up scan never re-ingest it. Cleanup is physical (`secure_delete`, FTS `optimize`, `VACUUM`, WAL truncate); re-running `forget <id>` on an already-forgotten id retries it. `forget --repo` lists the matched repo keys (capped at 10) before its confirmation prompt (and before deleting with `--yes`).
- `towit search --only text|metadata` and `--repo <path|name>` (matches a repo key exactly, by its final path component, or by a final component that starts with `name.`, so `--repo studio-app` also finds `studio-app.phase-2a-payments`; the key itself is the git common directory of the session's working directory, resolved once at first archive and kept on re-ingest, so a session first archived after its worktree was deleted keeps its own working directory as key). Results gain a Turn and Snippet column in the table, and `seq`, `snippet`, and `score` fields in JSON and CSV.
- `towit search` retries with any-term (OR) matching when an all-terms search finds nothing and there are two or more terms, printing `No results for all terms; showing results matching any term.` to stderr (stdout stays parseable for `--format json` and `csv`). It does not apply with `--or` or `--only metadata`.
- `towit prune --archive` and `--yes`, and a "Likely removed by claude purge" report listing archived conversations whose whole project folder is gone.
- **Configuration:** `[ingest]` section (`redact`, `extra_patterns`, `include_subagents`, `folders`) and `[indexing] enabled` (set `false` for archive-only operation with zero API spend).
- **Secret redaction.** Secret-shaped strings are replaced with `[REDACTED:<kind>]` before text is archived and before the indexing transcript is sent to `claude -p`. Best effort. Stored rows are redacted at ingest and never rewritten; export prompts are redacted at send time. `towit export --summarize` and `export --topic --summarize` apply the same redaction (including `extra_patterns`) to what they send to `claude -p` when `ingest.redact` is on; for `--topic` this also covers stored summaries of conversations indexed by 0.8.2 or earlier. With `ingest.redact = false`, text is sent unchanged.
- `towit doctor` (now up to 17 checks): SQLite FTS5 availability; archive schema (tables, `PRAGMA user_version`) and an FTS5 integrity check that fails only on real corruption and warns if the database is locked or read-only; all three hook events registered; hook command paths exist (fail if none resolve, warn if only some do); a warning when `disableAllHooks` is true in the settings file it reads.
- `towit stats` prints archived and metadata-only conversation counts, archived message count, and database size in their own block.
- The schema migrates automatically on first use: databases created by earlier versions are upgraded in place (tracked with `PRAGMA user_version`), and `towit setup` still works as before.

### Changed

- **`towit search` default scope now includes message text** together with keywords, titles, and summaries (previously keywords only). Conversations with a metadata match rank first, then by `bm25` relevance of the best message. Use `--only metadata` for the old scope. Text-only matches are capped at 50; arguments containing spaces are exact phrases; FTS5 operators in input are treated literally.
- **`towit prune` no longer removes archived conversations by default**; it removes only entries that were never archived and whose transcripts are missing. Use `prune --archive` for the old behavior.
- `towit backfill` now archives message text for every transcript on disk (and only runs the LLM for sessions that are not yet indexed, unless `--force`). `--dry-run` reports what would be indexed.
- The transcript sent to Claude for analysis is now redacted.
- The hooks archive in a detached background process; LLM indexing runs after archiving unless `[indexing] enabled = false`. `Stop` and `SessionEnd` can both trigger indexing for one session, which may cost an extra API call.
- JSON search output keeps the existing `id` key (it does not become `conversation_id`) and adds `seq`, `snippet`, and `score`.
- `towit stats` labels its total "Total conversations" (was "Conversations indexed"), because it counts archive-only rows too; scripts that grep the old label will break. `towit list` also shows the first user message as the title of archive-only conversations.
- Teardown, implode, and doctor wording now refers to the hooks rather than "the stop hook". `teardown` and `implode` delete the archive.

### Upgrading

- Existing installs only have the `Stop` hook. Re-run `towit install-hook` to add `SessionEnd` and `SessionStart` (`towit doctor` warns until you do), then `towit backfill` to archive transcripts that are still on disk.
- **`claude purge` and Claude Code's retention sweep do not delete the To Wit archive.** Use `towit forget` to remove data.
- The archive adds roughly 0.7 MB per top-level session on a heavy-use project (see the README).

### Fixed

- `install` now links into `~/.local/bin` (created if missing) by default instead of `/usr/local/bin`, which is root-owned on Apple Silicon Macs and made the documented install command fail with a bare "Permission denied". It also explains a non-writable install directory and warns when the directory is not on `PATH`. `uninstall` and `towit implode --install-dir` default to the same directory; if you installed into `/usr/local/bin`, pass `--install-dir /usr/local/bin` (or the argument to `uninstall`).
- `towit setup --full` now generates `~/.towit/config.toml` as documented.
- `towit teardown` and `towit implode` now also remove `catalog.db-wal`, `-shm` and `-journal` (a killed ingest could leave message text in the write-ahead log).
- `~/.towit/errors.log` and its rotated copies are created owner-only (`0600`); looser existing files are tightened.

### Security

- Secret redaction (applied to a full tool value, error or message before the 200, 300 and 50,000 character caps, so a secret cut at a cap is not left in part) before archiving and before the indexing transcript is sent to Claude, and (at send time) before `export --summarize` and `export --topic --summarize` send a transcript or stored summaries (best effort; see SECURITY.md).
- `towit forget` provides permanent, physical deletion of archived conversations (including a session's subagent conversations when forgetting it by id), with a tombstone so they are not re-ingested. `towit prune --archive` deletes archived text just as physically (FTS merge, `VACUUM`, WAL truncate) but without a tombstone; a default `prune` of metadata-only rows stays a plain delete.
- `towit show` strips terminal control sequences from archived text before printing it; `towit search` and `towit list` do the same for table output and collapse newlines.
- `towit export --summarize` now runs `claude` with the scoped environment allowlist (as indexing already did) instead of the full environment.
- FTS5 search input is escaped into quoted phrases and bound as a parameter; the `git rev-parse` subprocess used for repo grouping uses a list command, the scoped environment, and a 5-second timeout.

## [0.8.2] - 2026-04-17

### Fixed

- Add `--no-session-persistence` to `claude -p` analysis calls so towit's indexing sessions are not saved to disk and do not appear in Claude Code's `/resume` picker.

## [0.8.1] - 2026-04-08

### Fixed

- README Usage section: added missing `doctor` subcommand, corrected `export --format` to show `md|json`, fixed `setup --hook` wording, reordered `prune` to match `towit help` output.

## [0.8.0] - 2026-04-08

### Added

- **`towit doctor` subcommand**: runs 15 health checks across 5 categories and prints a plain-text report with `[PASS]`, `[WARN]`, or `[FAIL]` per check. Exits 0 when all checks pass or only warnings are present; exits 1 on any failure. Never performs automatic remediation — each failing check includes a remediation hint.
  - **Python**: version ≥ 3.11 required for TOML config support
  - **Claude CLI**: `claude` binary present on `$PATH`
  - **Config file**: existence, TOML validity, unknown section/key warnings, `TOWIT_DB_PATH` deprecation warning
  - **Database**: file exists, read/write permissions (600), directory permissions (700), required tables present, schema up to date
  - **Stop hook**: Claude Code `settings.json` exists, hook registered, hook script present on disk
- Color output in `towit doctor`: `[PASS]` in green, `[WARN]` in bold yellow, `[FAIL]` in red, remediation hints in dark yellow. Colors are applied only when stdout is a TTY; plain text otherwise.

## [0.7.0] - 2026-04-08

### Added

- **Indexing cost controls**: new `[indexing]` section in `~/.towit/config.toml` with 9 settings to tune Claude API spend:
  - `model` (default: `"haiku"`) — model passed to `claude -p`; use `"default"` to inherit your Claude Code default, or any alias/full model ID
  - `reindex_delta` (default: `2`) — exchanges (user+assistant pairs) that must occur before a resumed session is re-analyzed; prevents re-indexing on every turn of a long conversation
  - `min_topics` / `max_topics` (defaults: `1` / `5`) — range of topic tags Claude assigns per conversation
  - `min_keywords` / `max_keywords` (defaults: `15` / `30`) — range of keywords Claude extracts per conversation
  - `min_summary_sentences` / `max_summary_sentences` (defaults: `3` / `6`) — sentence range for the generated summary
  - `transcript_max_chars` (default: `8000`) — character cap on the transcript excerpt sent to Claude
- `towit setup --config` now generates a fully commented `[indexing]` section in the starter config file
- README `## Configuration` section documents all settings with a cost-estimates table

## [0.6.0] - 2026-04-08

### Added

- **Keywords field**: conversations are now indexed with 15–30 specific keywords extracted from the content — identifiers, method/class names, error messages, domain terminology, proper nouns, filenames, plan names, etc. Stored in a normalized `keywords` table with efficient indexed lookups.
- `towit search --topic`: new flag to include topics in search scope (topics are no longer searched by default).
- `towit list --keyword <name>`: new filter to list conversations by keyword.
- Keywords included in all output formats: table (Keywords column), JSON (`keywords` array), CSV (`keywords` column). Topics retained in JSON and CSV.

### Changed

- `towit search` default scope is now **keywords** instead of topics. Use `--topic` to include topics, `--all` to include keywords, topics, summaries, and titles.
- Analysis prompt expanded: summary now requests 3–6 sentences with emphasis on capturing context for wide-ranging conversations.
- Table output column renamed from "Topics" to "Keywords" in both `towit search` and `towit list`.

## [0.5.1] - 2026-04-07

### Fixed

- Stop hook no longer blocks Claude Code while waiting for the Claude API to analyze a session. Indexing now runs as a detached background process, so the hook exits immediately after validating the session path.

## [0.5.0] - 2026-04-06

### Added

- Config file support: To Wit now reads `~/.towit/config.toml` (TOML format) for persistent configuration. Generate a starter file with `towit setup --config` or `towit setup --full`.
- `towit setup --config` flag: generates a commented starter `~/.towit/config.toml` with all options documented; does nothing if the file already exists.

### Changed

- `TOWIT_DB_PATH` environment variable is deprecated. Set `[database] path` in `~/.towit/config.toml` instead. `TOWIT_DB_PATH` continues to work but emits a deprecation warning. Migration:

  ```toml
  # ~/.towit/config.toml
  [database]
  path = "/your/custom/path/catalog.db"
  ```

- Minimum Python version bumped to **3.11** (required for stdlib `tomllib`).
- `towit setup --full` now also generates the config file as its first step.

## [0.4.0] - 2026-04-06

### Changed

- Project renamed from **claudecat** to **To Wit**; CLI command is now `towit`
- All `CLAUDECAT_*` environment variables renamed to `TOWIT_*`: `TOWIT_DB_PATH`, `TOWIT_SETTINGS_PATH`, `TOWIT_INDEXING`
- Data directory moved from `~/.claudecat/` to `~/.towit/`; existing data must be moved manually: `mv ~/.claudecat ~/.towit`
- Hook path updated; re-run `towit install-hook` after upgrading to update the path in `~/.claude/settings.json`
- GitHub repository renamed from `chrisbloom7/claudecat` to `chrisbloom7/to-wit`

## [0.3.0] - 2026-04-03

### Added
- `search --all` flag: searches topics, summaries, and titles simultaneously; mutually exclusive with `--summary` and `--title`
- `search --format json|csv` and `list --format json|csv`: structured output for agent consumption; `--format json` emits a JSON array with `id`, `title`, `topics` (array), `cwd`, and `date` fields

### Removed
- `search --csv` and `list --csv` flags replaced by `--format csv` for consistency with `export --format`

### Changed
- `open` subcommand renamed to `resume` to match Claude Code's `--resume` flag terminology; `open` remains as a deprecated alias with a warning

### Fixed
- `backfill --dry-run` now applies the same `should_index` preflight filter as a live run, so short/trivial sessions are counted as skipped rather than inflating the "would index" total
- `setup` now runs schema migrations on existing databases, fixing a "no such column: message_count" error on backfill and indexing for databases created before that column was added

## [0.2.0] - 2026-03-31

### Added
- `implode` subcommand: full uninstall in one command — removes stop hook, database, and binary symlink, then prints the data directory path (with any remaining files) so nothing is left behind unexpectedly
- `uninstall` script now delegates to `claudecat implode` instead of duplicating the teardown + symlink removal logic
- Resumed conversations are now re-indexed when new messages are detected, instead of being silently skipped
- Re-indexing passes the previously assigned topics to Claude with a preference hint, reducing topic drift across sessions
- `message_count` column added to the `conversations` table; existing databases are migrated automatically on next `setup` or first use

## [0.1.1] - 2026-03-31

### Changed
- Moved database default location from `~/.claude/catalog/` to `~/.claudecat/`
- Hook now installs to `~/.claude/settings.json` (global) instead of `settings.local.json`
- Hook install merges into an existing empty-matcher Stop entry rather than appending a separate one

### Security
- Database directory and file are now created with owner-only permissions (`0700`/`0600`)
- Hook error logging added: exceptions are written to `~/.claudecat/errors.log` with rotation (100 KB, 2 backups) instead of being silently discarded
- Hook path validation: `transcript_path` and derived JSONL paths are verified to be within `~/.claude/projects/`; `session_id` is validated against an alphanumeric format before use in path construction
- SQL injection guard: added comment and runtime assertion enforcing that dynamic WHERE clause conditions are hardcoded parameterized strings only
- Subprocess environment scoped to an allowlist of prefixes (`HOME`, `PATH`, `CLAUDE_*`, `ANTHROPIC_*`, etc.) instead of inheriting the full parent environment
- Symlinked JSONL files are excluded from backfill glob traversal
- `CLAUDECAT_SETTINGS_PATH` override validated to be within `~/.claude/` or the system temp directory
- JSON fallback regex changed to non-greedy to avoid large-span matches on long output
- CI `actions/checkout` pinned to SHA digest instead of mutable `v4` tag
