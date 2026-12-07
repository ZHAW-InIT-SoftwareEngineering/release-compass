# 19. The system under test provides its configuration

Date: 2026-12-07

## Status

Accepted; amends 0010 and 0016

## Context

Release Compass assesses releases of another application, the system under
test (SUT), e.g. TeaStore. Its reports, gate targets, mappings, LLM choice,
CI/CD target, trace settings and secrets lived in this repository's
`configs/`, `data/raw/` and `.env`, with paths relative to the working
directory. Assessing another SUT meant editing the code repository, and
Docker baked the config into the image. A separate config repository was
proposed, but it adds a third place to keep in sync. A later MCP interface for
agent harnesses (Claude Code, Codex) needs the same input.

## Decision

- The SUT provides one folder, the config dir, e.g.
  `TeaStore_internal/.release-compass/`. Release Compass runs from its own
  repository and reads it via `python -m src.main --config-dir <dir>`.
- `application/local.yaml` is the only fixed entry point. It names the LLM,
  trace and CI/CD configs (`system.llm`, `system.trace`, `system.cicd`),
  mappings, gate targets and reports.
- Relative paths in `local.yaml` resolve against the config dir during
  validation; absolute paths stay as they are. Nothing depends on the working
  directory.
- Secrets are read only from `<dir>/.env`; shell values stay ignored. Runtime
  state (knowledge base, SQLite store, Phoenix log) is written to
  `<dir>/data/`. The SUT gitignores `.env` and `data/`.
- The code repository holds no SUT config. Schemas stay in `src/configs/`;
  tests use `tests/example_sut/config_dir/`.
- Wiring without the LLM (import, assessment, questions) is separate from the
  chat wiring, so an MCP server can reuse it.

## Alternatives

- **Separate config repository and published image.** Rejected: a third
  repository and an image release per change, while the SUT already versions
  its own reports.
- **Keep `configs/` and swap files per SUT.** Rejected: mixes SUT data with
  code and does not scale to several SUTs.

## Consequences

- A new SUT needs no code change; what it must provide is listed in
  `docs/wiki/system_under_test.md`.
- The `local.yaml` schema and the CLI flag become a contract: a schema change
  must be applied to every config dir.
- Stored source paths are absolute, so a moved config dir with an existing
  store records new path aliases (ADR 0008).
- Docker mounts the config dir at `/config`; config changes need no rebuild.
