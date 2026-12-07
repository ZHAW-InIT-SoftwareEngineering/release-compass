# release-compass wiki

Detailed documentation for working on release-compass. For setup and a
project overview, start with the [README](../../README.md). For why things
are the way they are, see the [ADRs](../adrs/); wiki pages explain how and
link to the relevant ADR rather than repeating it.

## Pages

| Page | Answers |
| --- | --- |
| [Configuration](configuration.md) | Which config files exist, why, how they relate and what changing them does |
| [System under test](system_under_test.md) | What an application must provide to be assessed: the config dir and its contents |
| [Report sources](report_sources.md) | Which report types (sources) are supported, how they are ingested, how to add one |
| [Gates and metrics](gates_and_metrics.md) | Which quality gates and metrics exist, how they are scored and used, how to add a metric |
| [Adding a gate type](add_gate.md) | Step-by-step guide for a new quality gate |

## Glossary

The code uses these terms precisely; "report type" in everyday use usually
means a **source**.

| Term | Meaning | Where |
| --- | --- | --- |
| **Report** | One evaluated system state, e.g. one release candidate. Built from one or more source files, at most one per gate type. Identified by the hash of its files' contents (ADR 0018). | `src/domain/report.py` |
| **Source** | A tool's HTML report format, e.g. `locust` or `mochawesome`. A mapping YAML turns one file of that format into exactly one gate (ADR 0011). | `<config-dir>/ingestion/<source>.yaml` |
| **Gate** (gate type) | A quality dimension of a report, e.g. `performance` or `functionality`. Passes or fails on its own (ADR 0005). | `src/domain/gates/<gate>/` |
| **Gate run** | One gate's data inside one report, filled from one source file. | `Gate` dataclasses |
| **Metric** | What a gate scores, e.g. `response_time` or `test_outcomes`. Each configured metric has exactly one target. | `supported` in `measurements.py` |
| **Aggregation** (statistic) | How a metric is summarized, e.g. `p90`, `tps`, `pass_rate_percent`. A target names one; `compare_gate` can compare any supported one. | `supported` in `measurements.py` |
| **Measurement** | One value of a metric for one item (transaction, test or whole run), with unit and weight. | `src/domain/scoring.py` |
| **Target** | Accepted range (`min`/`max`) and unit for a metric's aggregation, plus the `score` threshold. | `<config-dir>/gates/<gate>/<gate>_gate.yaml` |
| **Outcome** | `pass`, `fail` or `unknown`; given to metrics, gates and reports. | `src/domain/assessment.py` |
| **Baseline** | The latest earlier passing gate run of the same type, or the latest earlier passing report (ADR 0006). Used to explain changes, never to decide acceptance. | store rules |
| **Assessment version** | Hash of all gate targets. Changing a target creates a new version, and every report is assessed again for it (ADR 0013). | `src/application/use_cases/assess_reports.py` |
| **Store** | Where reports and results are kept: the knowledge base (default) or SQLite, behind the same port (ADR 0013). | `src/adapters/outbound/` |
