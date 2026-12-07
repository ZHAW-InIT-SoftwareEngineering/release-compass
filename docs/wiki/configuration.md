# Configuration

Everything specific to the system under test (SUT), a tool, a gate, a
threshold or an environment is configured in YAML, not hard-coded. A new
report, a new source for an existing gate or a changed threshold therefore
needs no code change (ADR 0011, ADR 0012). Every file is validated by a
Pydantic model at startup, so a wrong value stops the agent before anything is
imported.

The YAML files live in the **config dir** that the SUT provides, e.g.
`TeaStore_internal/.release-compass/`, not in this repository (ADR 0019):

```bash
uv run python -m src.main --config-dir ../TeaStore_internal/.release-compass
```

What a SUT must put there is listed in
[System under test](system_under_test.md). All paths below are relative to the
config dir; `tests/example_sut/config_dir/` is a minimal example used by the tests.

## Overview

| File | Configures | Schema (Pydantic model) | Loaded by |
| --- | --- | --- | --- |
| `application/local.yaml` | Store, LLM/trace/CI/CD files, sources, required gates, reports to import | `src/configs/application/local.py` | `src/main.py` |
| `ingestion/<source>.yaml` | How one tool's HTML is turned into one gate | `src/configs/ingestion/html_mapping.py` | via `ingestion.mappings` |
| `gates/<gate>/<gate>_gate.yaml` | Targets and thresholds of one gate | `src/configs/gates/targets.py` | via `gates` |
| `llm/<provider>.yaml` | LLM endpoint and parameters, e.g. `openrouter` or `sglang` (self-hosted, ADR 0016) | `src/configs/llm/llm_config.py` | via `system.llm` |
| `cicd/github_dispatch.yaml` | Target of `cicd_tool` | `src/configs/cicd/github_dispatch_config.py` | via `system.cicd` |
| `trace/trace.yaml` | Phoenix tracing | `src/configs/trace/trace_config.py` | via `system.trace` |
| `.env` | Secrets (API key, GitHub token); not committed | `src/configs/env.py` | named by `api_key_env` / `token_env` |
| `data/` | Written at runtime: knowledge base, SQLite store, Phoenix log; not committed | | |

Only `application/local.yaml` has a fixed path (`src/configs/config_dir.py`).
It is the hub that points to every other file. Its relative paths resolve
against the config dir; absolute paths are kept:

```text
application/local.yaml
├── system.llm          llm/openrouter.yaml or llm/sglang.yaml
├── system.trace        trace/trace.yaml
├── system.cicd         cicd/github_dispatch.yaml
├── ingestion.mappings  source → ingestion/<source>.yaml
├── gates               gate   → gates/<gate>/<gate>_gate.yaml
└── data.reports        report → per gate: { path: reports/…html, source }
```

Ingestion mappings and gate targets reject unknown keys and require every
key, so a typo or a forgotten field fails validation. The other files
accept only their known fields but ignore extra keys and fill in defaults.

## Application config

`application/local.yaml`; the README shows a
[full example](../../README.md#application-config).

| Key | Meaning |
| --- | --- |
| `system.store` | `knowledge_base` (default) or `sqlite` |
| `system.kb_dir` | Folder of the Turtle files; required for `knowledge_base` |
| `system.db_path` | SQLite file; required for `sqlite` |
| `system.llm` | LLM config file, e.g. `llm/openrouter.yaml` or `llm/sglang.yaml` (see [Self-hosted LLM](../../README.md#self-hosted-llm)) |
| `system.trace` | Trace config file, e.g. `trace/trace.yaml` |
| `system.cicd` | CI/CD dispatch config file, e.g. `cicd/github_dispatch.yaml` |
| `ingestion.mappings` | Source name → mapping YAML. Every `source` used in `data.reports` must be listed. |
| `gates` | Required gate type → targets YAML. A report passes only if every gate listed here is present and passes (ADR 0005). Every gate type used in `data.reports` must be listed. |
| `data.reports` | Reports to import, in chronological order. Each has `gates: {<gate>: {path, source}}` and optional fallback `generated_at_date` / `generated_at_time` (both or neither), used only if no file states a timestamp. |

Startup checks that every gate type in `gates` is a registered gate
(`src/domain/gates/registry.py`) and that its targets file covers exactly
that gate's metrics.

## Ingestion mappings

`ingestion/<source>.yaml` has three sections: `extractor` (where the
JSON sits in the HTML), `report` (the timestamp) and `gates` (exactly one
gate). Details and the path syntax are in
[Report sources](report_sources.md#mapping-file).

## Gate targets

`gates/<gate>/<gate>_gate.yaml` holds one entry per metric of the
gate; see [Gates and metrics](gates_and_metrics.md#configuring-targets).

```yaml
metrics:
  <metric>:
    target: { aggregation: <aggregation>, unit: <unit>, min: <number|null>, max: <number|null> }
    score: <0..1>
```

The current performance values are placeholders, not agreed requirements
(see the comment in `performance_gate.yaml`).

## LLM, CI/CD and trace

| File | Keys |
| --- | --- |
| `llm/openrouter.yaml`, `llm/sglang.yaml` | `model_name`, `base_url` (any OpenAI-compatible API, ADR 0001), `api_key_env`, `temperature` (default 0.7), `max_completion_tokens` (1–8000), `max_retries` (2–4) |
| `cicd/github_dispatch.yaml` | `owner`, `repo`, `event_type`, `token_env`, `timeout_seconds` (default 10), `api_url` (default `https://api.github.com`) |
| `trace/trace.yaml` | `enabled`, `auto_start`, `startup_timeout_seconds`, `endpoint`, `project_name`, `service_name`, `export_timeout_seconds` |

`api_key_env` and `token_env` name a key in the config dir's `.env`; secrets
never go into YAML. Values set in the shell are ignored. See
[Environment](../../README.md#environment).

## What a change does

| Change | Effect on the next start |
| --- | --- |
| New entry at the end of `data.reports` | Imported and assessed. Older than the latest stored report → rejected as backdated (ADR 0008). |
| A report's file replaced, added or removed | New report identity (ADR 0018). Usually backdated, so delete `data/kb` (or the SQLite file) and import again. |
| Target or `score` changed | New assessment version: all stored reports are assessed again. Earlier versions stay in `data/kb/assessment-<version>.ttl`. |
| Mapping YAML changed | Affects only reports imported afterwards; stored reports keep their values. Delete the store to re-import. |
| `system.store` switched | The other store is used as is; on first use it is empty and imports every configured report. |
| LLM, CI/CD or trace config changed | Takes effect directly; stored data is unaffected. |

In Docker, the config dir is mounted at `/config`, so no rebuild is needed
after a change.
