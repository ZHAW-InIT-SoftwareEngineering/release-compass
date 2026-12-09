# Configuration

Everything specific to a tool, a gate, a threshold or an environment is
configured in YAML under `configs/`, not hard-coded. A new report, a new
source for an existing gate or a changed threshold therefore needs no code
change ([ADR 0011](../adrs/0011_config_driven_html_ingestion.md),
[ADR 0012](../adrs/0012_score_performance_against_target_ranges.md)). Every
file is validated by a Pydantic model at startup, so a wrong value stops the
agent before anything is imported.

## Overview

| File | Configures | Schema (Pydantic model) | Loaded by |
| --- | --- | --- | --- |
| `configs/application/local.yaml` | Store, sources, required gates, reports to import | `src/configs/application/local.py` | `src/chat_session.py` |
| `configs/ingestion/<source>.yaml` | How one tool's HTML is turned into one gate | `src/configs/ingestion/html_mapping.py` | via `ingestion.mappings` |
| `configs/gates/<gate>/<gate>_gate.yaml` | Targets and thresholds of one gate | `src/configs/gates/targets.py` | via `gates` |
| `configs/llm/<provider>.yaml` | LLM endpoint and parameters: `openrouter` (default) or `sglang` (self-hosted, [ADR 0016](../adrs/0016_self_host_the_llm_with_sglang.md)) | `src/configs/llm/llm_config.py` | via `system.llm` |
| `configs/cicd/github_dispatch.yaml` | Target of `cicd_tool` | `src/configs/cicd/github_dispatch_config.py` | `src/chat_session.py` |
| `configs/trace/trace.yaml` | Phoenix tracing | `src/configs/trace/trace_config.py` | `src/main.py` |
| `.env` | Secrets (API key, GitHub token) | `src/configs/env.py` | named by `api_key_env` / `token_env` |

The paths of the CI/CD, trace and application configs are fixed in code.
`local.yaml` is the hub that points to the LLM config and all
report-related files:

```text
configs/application/local.yaml
├── system.llm          configs/llm/openrouter.yaml or sglang.yaml
├── ingestion.mappings  source → configs/ingestion/<source>.yaml
├── gates               gate   → configs/gates/<gate>/<gate>_gate.yaml
└── data.reports        report → per gate: { path: data/raw/reports/…html, source }
```

Ingestion mappings and gate targets reject unknown keys and require every
key, so a typo or a forgotten field fails validation. The other files
accept only their known fields but ignore extra keys and fill in defaults.

## Application config

`configs/application/local.yaml`; the README shows a
[full example](../../README.md#application-config).

| Key | Meaning |
| --- | --- |
| `system.store` | `knowledge_base` (default) or `sqlite` |
| `system.kb_dir` | Folder of the Turtle files; required for `knowledge_base` |
| `system.db_path` | SQLite file; required for `sqlite` |
| `system.llm` | LLM config file; default `configs/llm/openrouter.yaml`, or `configs/llm/sglang.yaml` (see [Self-hosted LLM](../../README.md#self-hosted-llm)) |
| `ingestion.mappings` | Source name → mapping YAML. Every `source` used in `data.reports` must be listed. |
| `gates` | Required gate type → targets YAML. A report passes only if every gate listed here is present and passes ([ADR 0005](../adrs/0005_separate_gate_and_report_acceptance.md)). Every gate type used in `data.reports` must be listed. |
| `data.reports` | Reports to import, in chronological order. Each has `gates: {<gate>: {path, source}}` and optional fallback `generated_at_date` / `generated_at_time` (both or neither), used only if no file states a timestamp. |

Startup checks that every gate type in `gates` is a registered gate
(`src/domain/gates/registry.py`) and that its targets file covers exactly
that gate's metrics.

## Ingestion mappings

`configs/ingestion/<source>.yaml` has three sections: `extractor` (where the
JSON sits in the HTML), `report` (the timestamp) and `gates` (exactly one
gate). Details and the path syntax are in
[Report sources](report_sources.md#mapping-file).

## Gate targets

`configs/gates/<gate>/<gate>_gate.yaml` holds one entry per metric of the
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
| `configs/llm/openrouter.yaml`, `configs/llm/sglang.yaml` | `model_name`, `base_url` (any OpenAI-compatible API, [ADR 0001](../adrs/0001_use_openai_compatible_llm_client.md)), `api_key_env`, `temperature` (default 0.7), `max_completion_tokens` (1–8000), `max_retries` (2–4) |
| `configs/cicd/github_dispatch.yaml` | `owner`, `repo`, `event_type`, `token_env`, `timeout_seconds` (default 10), `api_url` (default `https://api.github.com`) |
| `configs/trace/trace.yaml` | `enabled`, `auto_start`, `startup_timeout_seconds`, `endpoint`, `project_name`, `service_name`, `export_timeout_seconds` |

`api_key_env` and `token_env` name a key in `.env`; secrets never go into
YAML. Values set in the shell are ignored. See
[Environment](../../README.md#environment).

## What a change does

| Change | Effect on the next start |
| --- | --- |
| New entry at the end of `data.reports` | Imported and assessed. Older than the latest stored report → rejected as backdated ([ADR 0008](../adrs/0008_incremental_import_and_history.md)). |
| A report's file replaced, added or removed | New report identity ([ADR 0018](../adrs/0018_build_one_report_from_several_sources.md)). Usually backdated, so delete `data/kb` (or the SQLite file) and import again. |
| Target or `score` changed | New assessment version: all stored reports are assessed again. Earlier versions stay in `data/kb/assessment-<version>.ttl`. |
| Mapping YAML changed | Affects only reports imported afterwards; stored reports keep their values. Delete the store to re-import. |
| `system.store` switched | The other store is used as is; on first use it is empty and imports every configured report. |
| LLM, CI/CD or trace config changed | Takes effect directly; stored data is unaffected. |

In Docker, `configs/` is baked into the image: rebuild after any change.
