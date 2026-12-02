# Proposal: Externalized configuration for Release Compass

## Goal

Use Release Compass on an application **without cloning the Release Compass
code repository**. A user only works with configuration: gates, thresholds,
report sources and test reports.

## Idea

Split code and configuration into two repositories that meet only at runtime:

```
 release-compass (code)                    release-compass-config (this repo)
 src/, Dockerfile                          teastore/  (one folder per application)
        │                                         │
        │ CI builds on merge / tag                │ user runs inside teastore/:
        ▼                                         │   docker compose run --rm agent
 ┌──────────────────────────────┐   pulled        │
 │ Docker image on ghcr.io      │ ───────────────►│
 │ release-compass:v0.1.0       │                 ▼
 │ (agent code + locked deps)   │        container reads teastore/ mounted
 └──────────────────────────────┘        at /config  (--config-dir /config)
```

- **Code repo** produces one artifact: a versioned Docker image.
- **Config repo** holds one folder per application, plus a `compose.yaml` that
  names the image tag to run.
- **Link** between the two: the image tag in `compose.yaml`. Bumping it is a
  one-line commit, so every config version records the code version it runs
  with (auditability, cf. issue #36).

## User flow

```bash
git clone git@github.com:ZHAW-InIT-SoftwareEngineering/release-compass-config.git
cd release-compass-config/teastore
cp .env.example .env              # API keys
docker compose run --rm agent     # chat in the terminal, traces at localhost:6006
```

Developers keep the local loop without Docker:

```bash
uv run python -m src.main --config-dir ../release-compass-config/teastore
```

## Application folder

```
teastore/
├── application/local.yaml   entry point: store, LLM, mappings, gates, reports
├── gates/                   TeaStore's thresholds
├── ingestion/               report format mappings (Locust, Mochawesome)
├── llm/  cicd/  trace/      LLM endpoint, dispatch target, tracing
├── reports/                 test reports to assess
└── compose.yaml             image tag + mount   (to add)
```

All paths resolve against the application folder. Adding an application means
copying `teastore/` and replacing reports, gates and dispatch target.

## Changes in release-compass

1. `--config-dir` argument; config, report, `.env` and store paths resolve
   against it.
2. Dockerfile no longer bakes in `configs/`. Config is mounted, so changing it
   needs no rebuild.
3. GitHub Action builds and pushes the image to ghcr.io on merge to `main` and
   on version tags.
4. Tests use their own fixture configs, and `configs/` is removed from the
   code repo.
5. ADR recording the decision.

## Why Docker (and not `uvx`)

- **Reproducible**: the image is built from `uv.lock` (`uv sync --frozen`).
  `uvx` resolves dependencies from `pyproject.toml` lower bounds instead.
- **Full stack**: Phoenix, and optionally SGLang, run from one compose file.
- **Builds on what exists**: `docker/Dockerfile` and `docker/compose.yaml`
  are already in the code repo.

## Trade-offs

- Users need Docker installed.
- The config schema lives in the code (`src/configs/`). Changing it needs
  tagged releases and a matching config update, and a feature can span two PRs.
- The CLI flags and the config format become a contract for config repos.

## Open questions

1. Is Docker acceptable as the user prerequisite?
2. Should shared report-format mappings (`ingestion/`) move to the image as
   defaults, or stay copied per application?
3. Versioning: tag code releases (`v0.1.0`, …) and pin them in `compose.yaml`?

## Status

`teastore/` is populated in this repo (configs and example reports, paths
relative to the folder). The code-side changes are not started yet.
