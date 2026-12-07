# Plan: Application-owned configuration (`--config-dir`)

## Context

`docs/implementation/external_config/PROPOSAL.md` planned a third repo
(`release-compass-config`) plus a ghcr.io image. New direction:

- The **assessed application** (TeaStore_internal) owns everything specific to
  it: reports, gates, ingestion mappings, LLM choice, CI/CD target, trace
  settings, and its `.env`.
- **Release Compass** stays a standalone tool run from its own repo. It reads
  that data through a single `--config-dir` argument. TeaStore installs nothing
  and does not run Release Compass.
- Later (not in this change) the same entry point is exposed over MCP, for
  Claude Code, Codex and other harnesses. No MCP tools or MCP CI/CD trigger yet.
  The wiring is only kept LLM-independent so that adapter can be added later.

Kept from the proposal: `--config-dir`, all paths resolve against it, no
`configs/` in the code repo, tests on fixtures, and an ADR. Dropped: the separate
config repo, compose-in-config-repo, ghcr.io publishing and the "Docker vs
uvx" question.

Target usage:
```bash
cd release-compass
uv run python -m src.main --config-dir ../TeaStore_internal/.release-compass
```

## Part A: TeaStore_internal (new branch `config-external` from `main`)

1. `git -C /home/gabc/00_projects/TeaStore_internal switch -c config-external`
2. Create `.release-compass/` at the repo root by copying the already prepared
   (untracked) folder `/home/gabc/00_projects/release-compass-config/teastore/`:
   ```
   .release-compass/
   ├── application/local.yaml   entry point (paths relative to this folder)
   ├── gates/  ingestion/  llm/  cicd/  trace/
   ├── reports/locust/ (10)  reports/mochawesome/ (14)   committed, ~30 MB
   ├── .env.example             OPENROUTER_API_KEY, SGLANG_API_KEY, HF_TOKEN, GITHUB_DISPATCH_TOKEN
   ├── .gitignore               .env, data/   (TeaStore's root .gitignore ignores neither)
   └── README.md                short: what this is, how Release Compass reads it,
                                link to docs/wiki/system_under_test.md (B9)
   ```
3. Add `system.trace: trace/trace.yaml` and `system.cicd: cicd/github_dispatch.yaml`
   to `local.yaml` (see B3), so `local.yaml` is the only fixed entry point.
4. Runtime state (`data/kb`, the SQLite db, `data/harness/phoenix.log`) is written
   to `.release-compass/data/` and gitignored.

`cicd/github_dispatch.yaml` already targets `TeaStore_internal` / `dummy-trigger`,
which matches `.github/workflows/dummy.yaml`.

## Part B: release-compass (this worktree, branch `config-external`)

### B1. CLI argument (`src/main.py`)
- Add an `argparse` parser with a required `--config-dir PATH` (stdlib, no new
  dependency). Resolve it once to an absolute path and fail with a clear error
  if `application/local.yaml` is missing.
- `main()` loads `local.yaml` first, then the trace config from `system.trace`.
  Remove `TRACE_CONFIG_PATH`.

### B2. One place for config paths
- New small module `src/configs/config_dir.py`, holding a frozen `ConfigDir`
  dataclass with `root`, `application` (= `root/application/local.yaml`),
  `env_file` (= `root/.env`) and `resolve(path)`. `resolve` returns absolute
  paths unchanged and joins relative ones onto `root`.
- `load_local_config(path, base_dir)` in `src/configs/application/local.py`
  resolves every path field after validation: `system.kb_dir`, `db_path`,
  `llm`, `trace`, `cicd`, `ingestion.mappings`, `gates`, and
  `data.reports[].gates[].path`. Callers then get absolute paths, and nothing
  downstream depends on the cwd.
- Drop the `configs/llm/openrouter.yaml` default on `SystemConfig.llm`
  (`local.py:15`) and make the field required.

### B3. Schema additions (`SystemConfig`)
- Add `trace: Path` and `cicd: Path` (required) next to `llm`. This replaces
  the hard-coded `CICD_CONFIG_PATH` (`src/chat_session.py:38`) and the trace path
  (`src/main.py:11`).

### B4. `.env` from the config dir (`src/configs/env.py`)
- Remove the module-level `ENV_FILE` pinned to the code repo root. Make
  `env_file` a required argument to `read_env_file`, and pass
  `config_dir.env_file` from the composition root.
- Thread it into `init_llm` (`src/llm/llm.py:10-12`) and the GitHub token read
  (`src/chat_session.py:192`).
- The "only .env, shell ignored" rule stays unchanged.

### B5. Composition root (`src/chat_session.py`)
- `build_chat_session(config_dir: ConfigDir)` replaces the
  `LOCAL_CONFIG_PATH`/`CICD_CONFIG_PATH` constants.
- For later MCP use: split out
  `open_assessment(config) -> (questions, current_report, current_outcome, assessment)`.
  It covers store, import, assess and questions, with no LLM.
  `build_chat_session` then adds dispatch, tools, LLM and graph on top. This is
  a pure extraction with no behavior change, and a future MCP adapter can reuse
  the first half without an API key.

### B6. Phoenix log (`src/harness/trace/phoenix.py:14`)
- Write the log to `<config-dir>/data/harness/phoenix.log`. Pass the path in
  from `main()` instead of using a cwd-relative constant.

### B7. Remove `configs/` from the code repo; tests use fixtures
- Delete `configs/`.
- Add `tests/example_sut/config_dir/`, a minimal valid config dir: `local.yaml` with
  1–2 reports, the gate YAMLs, the locust and mochawesome mappings,
  `llm/openrouter.yaml`, `cicd`, `trace`. Its report paths point at the
  existing `data/raw/reports/example_reports/...` via relative paths.
- Repoint the tests that read real configs:
  - `tests/test_chat_session.py`
  - `tests/configs/cicd/test_github_dispatch_config.py`
  - `tests/configs/llm/test_llm_config.py`
  - `tests/configs/ingestion/test_html_mapping.py`
  - `tests/configs/gates/test_targets.py`
  - `tests/adapters/outbound/test_html_report.py`
  - `tests/integration/test_report_lifecycle.py`
- New tests:
  - `tests/configs/test_config_dir.py`: relative paths resolve onto `root` and
    absolute paths stay unchanged.
  - `tests/configs/application/test_local.py`: all path fields resolve, run from
    a different cwd.
  - `tests/configs/test_env.py`: an explicit `env_file` is required and read.
  - `tests/test_main.py`: a missing `--config-dir` or missing `local.yaml`
    fails clearly.

### B8. Docker (minimal, keeps it working)
- `docker/Dockerfile`: drop `COPY configs ./configs` and add
  `ENTRYPOINT ["python","-m","src.main","--config-dir","/config"]`.
- `docker/compose.yaml`:
  - mount `${RC_CONFIG_DIR:?}` at `/config`. This replaces the `../.env` and
    `../data` mounts, since both now live in the config dir.
  - mount `./trace.yaml` over `/config/trace/trace.yaml`.
  - set sglang `env_file: ${RC_CONFIG_DIR}/.env`.
- No ghcr.io publishing.

### B9. Docs and ADR
- Replace `docs/implementation/external_config/PROPOSAL.md` with the new
  approach: application-owned config dir, standalone tool, MCP as the planned
  next interface.
- Update `docs/wiki/configuration.md` (fixed paths at line 21, rebuild note at
  line 101) and the `README.md` run instructions.
- New `docs/wiki/system_under_test.md`: what the system under test (the application
  being assessed, e.g. TeaStore_internal) must provide. Each item links to the
  schema in `src/configs/` that validates it.
  - **Config folder** with the fixed entry point `application/local.yaml`. All
    relative paths in it resolve against that folder.
  - **Test reports**: HTML files whose `source` has an ingestion mapping, listed
    in `data.reports` and grouped per gate (ADR 0018). The timestamp must be
    complete, either in the report or via `generated_at_*` (ADR 0009).
  - **Ingestion mappings**: one per report source, e.g. `locust`,
    `mochawesome` (ADR 0011).
  - **Gate targets**: one YAML per gate type used in `data.reports` (ADR 0005,
    0012, 0017).
  - **LLM config**: model, base URL and the name of the API key variable
    (ADR 0001, 0016).
  - **CI/CD target**: `cicd/github_dispatch.yaml`, plus a workflow in the
    system-under-test repo triggered by `repository_dispatch` with the configured
    `event_type` (TeaStore: `.github/workflows/dummy.yaml`).
  - **Trace config** (ADR 0010).
  - **`.env`** (not committed) with every key named by `api_key_env` and
    `token_env`. Ship a `.env.example`. The dispatch token needs permission
    to trigger `repository_dispatch` on the system-under-test repo.
  - **`.gitignore`** for `.env` and `data/`. Release Compass writes its KB,
    SQLite db and Phoenix log to `data/`.
  - **Compatibility**: the folder follows the schema of the Release Compass
    version it is run with.
- Part A's `.release-compass/README.md` links to this page.
- **ADR 0019 "Assessed application owns its configuration"** (≤3000 chars). I
  will show the draft text for approval before writing it (AGENTS.md).
  - Decision: `--config-dir`, all paths and `.env` relative to it, runtime state
    in `<dir>/data/`, no configs in the code repo.
  - Consequences: the config schema becomes a contract, and MCP will reuse the
    same entry point.
  - Also update ADR 0010, which names `configs/trace/trace.yaml` and the log
    path.

### Not in scope (kept in mind)
- MCP server and tools, and the CI/CD trigger over MCP. B5 prepares for them.
  Adding them later will need `uv add mcp`, which the developer runs.
- A console script or packaging (`[project.scripts]`) is not needed for
  `uv run python -m src.main`.
- The `release-compass-config` repo is not touched. It becomes obsolete once
  Part A lands.

## Verification
1. `uv run python -m unittest` (all green), `uv run ruff check`, `uv run ruff format --check`, `uv run ty check`.
2. `grep -rn "configs/" src tests docker` finds no leftover hard-coded config
   paths, only package names like `src/configs`.
3. End to end:
   ```bash
   cp ../TeaStore_internal/.release-compass/.env.example ../TeaStore_internal/.release-compass/.env  # add key
   uv run python -m src.main --config-dir ../TeaStore_internal/.release-compass
   ```
   Then ask "What is the current report's outcome and why?" and confirm the
   tool-based answer.
   - KB files appear in `TeaStore_internal/.release-compass/data/kb/`, and
     traces appear in Phoenix at localhost:6006.
   - `git -C ../TeaStore_internal status` shows no untracked `data/` or `.env`.
4. Missing `--config-dir` gives an argparse error. A wrong dir gives a clear
   "application/local.yaml not found" error.
