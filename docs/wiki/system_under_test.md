# System under test

Release Compass assesses releases of another application, the **system under
test** (SUT), e.g. [TeaStore_internal](https://github.com/ZHAW-InIT-SoftwareEngineering/TeaStore_internal).
The SUT provides one folder, the **config dir**, with everything specific to
it. Release Compass runs from its own repository and only reads that folder
(ADR 0019):

```bash
uv run python -m src.main --config-dir ../TeaStore_internal/.release-compass
```

The SUT installs and runs nothing. A new SUT needs no code change.

## What the config dir must contain

All relative paths in `application/local.yaml` resolve against the config dir.
Every file is validated at startup; the schemas in `src/configs/` are the
contract.

| Item | Where | Schema / rule |
| --- | --- | --- |
| **Entry point**: store, LLM, trace, CI/CD, mappings, gates, reports | `application/local.yaml` (fixed path) | `src/configs/application/local.py` |
| **Test reports**: HTML files, listed in `data.reports`, one file per gate (ADR 0018). Each report needs a complete timestamp, from a file or via `generated_at_date`/`generated_at_time` (ADR 0009). | e.g. `reports/` | `src/configs/application/local.py` |
| **Ingestion mapping** per report source, e.g. `locust`, `mochawesome` (ADR 0011) | e.g. `ingestion/<source>.yaml` | `src/configs/ingestion/html_mapping.py`, see [Report sources](report_sources.md) |
| **Gate targets** per gate type used in `data.reports` (ADR 0005, 0012, 0017) | e.g. `gates/<gate>/<gate>_gate.yaml` | `src/configs/gates/targets.py`, see [Gates and metrics](gates_and_metrics.md) |
| **LLM config**: model, base URL, name of the API key (ADR 0001, 0016) | `system.llm`, e.g. `llm/openrouter.yaml` | `src/configs/llm/llm_config.py` |
| **CI/CD target**: repository and `repository_dispatch` event type | `system.cicd`, e.g. `cicd/github_dispatch.yaml` | `src/configs/cicd/github_dispatch_config.py` |
| **Trace config** (ADR 0010) | `system.trace`, e.g. `trace/trace.yaml` | `src/configs/trace/trace_config.py` |
| **Secrets**: every key named by `api_key_env` and `token_env`; only this file is read, shell values are ignored | `.env` (not committed); ship a `.env.example` | `src/configs/env.py` |

## What the SUT repository must provide

- **A workflow for deployment**, triggered by `repository_dispatch` with the
  `event_type` set in the CI/CD config. TeaStore:
  `.github/workflows/dummy.yaml` (`dummy-trigger`). Release Compass sends the
  report ID and outcome as `client_payload`.
- **A dispatch token**: a fine-grained GitHub PAT for the SUT repository with
  *Contents: Read and write*, stored in `.env` under the `token_env` name.
  Without it, only `cicd_tool` fails.
- **A `.gitignore`** in the config dir for `.env` and `data/`. Release Compass
  writes the knowledge base, the SQLite store and the Phoenix log to `data/`.

## Compatibility

The config dir must match the schema of the Release Compass version it is run
with. A schema change in `src/configs/` must be applied to every SUT's config
dir. `tests/example_sut/config_dir/` is a minimal valid example kept in step with the
schema by the tests.
