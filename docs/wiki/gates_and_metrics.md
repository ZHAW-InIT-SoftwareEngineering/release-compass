# Gates and metrics

A **gate** is one quality dimension of a report. It scores one or more
**metrics**, each against one **target**. Scoring is deterministic Python
code; the LLM only explains the results (ADR 0005, ADR 0012). Terms are
defined in the [glossary](README.md#glossary).

## Supported gates

| Gate | Filled by | Measures | ADR |
| --- | --- | --- | --- |
| `performance` | `locust` | Response time, failures and throughput of a load test | [0012](../adrs/0012_score_performance_against_target_ranges.md) |
| `functionality` | `mochawesome` | Pass/fail of end-to-end tests | [0017](../adrs/0017_score_functionality_on_test_outcomes.md) |

Gates are registered in `src/domain/gates/registry.py`. Each gate's
`measurements.py` is the only place that knows its metrics.

## Supported metrics

| Gate | Metric | Aggregations | One measurement per | Weight | Unit | Current target |
| --- | --- | --- | --- | --- | --- | --- |
| performance | `response_time` | `mean`, `p50`, `p90`, `maximum` | transaction | its request count | `ms` | `p90` ≤ 3000, score 0.8 |
| performance | `request_outcomes` | `failure_rate_percent` | transaction | its request count | `%` | ≤ 1.0, score 0.8 |
| performance | `throughput` | `tps` | whole run | 1 | `req/s` | ≥ 40, score 0.8 |
| functionality | `test_outcomes` | `pass_rate_percent` | test | 1; 0 if pending or skipped | `%` (100 passed, 0 failed) | ≥ 100, score 1.0 |

The current performance targets are placeholders, not agreed requirements.
Every supported aggregation is stored at import, so `compare_gate` can
compare all of them, but only the one named in the target is scored.

## How scoring works

`src/domain/scoring.py`, the same for every gate:

1. **Measurement**: it meets the target if its value lies inside
   `[min, max]` (inclusive; `null` is unbounded). Weight 0 excludes it. A
   missing value or a unit different from the target's makes the whole
   metric `unknown`.
2. **Metric**: score = weighted share of included measurements that meet the
   target. The metric passes if score ≥ its configured `score`, otherwise it
   fails. With no included measurement it is `unknown`.
3. **Gate**: fails if any metric fails, passes if all pass, otherwise
   `unknown`.
4. **Report** (store rule): fails if any gate fails; passes only if every
   required gate (the keys of `gates` in `local.yaml`) is present and passes;
   otherwise `unknown` (ADR 0005).

Examples:

- `response_time` with transaction A (900 requests, p90 1200 ms) and B (100
  requests, p90 4000 ms): A meets ≤ 3000, B does not. Score = 900 / 1000 =
  0.9 ≥ 0.8 → pass. The failing transaction B is named in the evidence.
- `test_outcomes` with 20 tests, 2 skipped, 1 failed: 17 of 18 executed
  tests pass. Score ≈ 0.944 < 1.0 → fail. With `score: 0.9` → pass.

Baselines (the latest earlier passing gate run or report, ADR 0006) are
used only to explain changes, never to decide an outcome.

## Configuring targets

Each gate has `<config-dir>/gates/<gate>/<gate>_gate.yaml`, registered under
`gates` in `<config-dir>/application/local.yaml`:

```yaml
metrics:
  response_time:
    target: { aggregation: p90, unit: ms, min: null, max: 3000 }
    score: 0.8
```

| Key | Rule |
| --- | --- |
| metric name | Exactly one entry per supported metric of the gate, no more, no fewer |
| `aggregation` | One of the metric's supported aggregations |
| `unit` | Must equal the measurements' unit, otherwise the metric is `unknown` |
| `min`, `max` | Both keys required; `null` is unbounded; at least one set; `min` ≤ `max` |
| `score` | 0–1: share (by weight) of measurements that must meet the target |

Changing any target creates a new assessment version: on the next start
every stored report is assessed again; earlier results are kept (ADR 0013).
No re-import is needed.

## Using gates in the chat

- Ask why a report passed or failed. `explain_outcome` returns each gate's
  and metric's outcome, target, score and failing sources, plus missing
  required gates.
- Ask what changed. `get_baseline` names the baseline report and baseline
  gates; `compare_gate` compares one `gate_type`, `metric` and aggregation
  between two reports, matched by transaction or test name.
- `cicd_tool` runs only if the current report's outcome is `pass` and you
  approve it; otherwise it is refused without asking.

Every gate listed under `gates` is required; there are no optional gates.
To stop requiring a gate, remove it from `gates` and from every report in
`data.reports`.

## Adding a metric

Three cases, from cheapest to most work. A new gate type is covered in
[Adding a gate type](add_gate.md).

### Score another supported aggregation

Example: score `response_time` on `p50` instead of `p90`. Change
`aggregation` (and the range) in the gate's targets file. Config only; a
new assessment version is created on the next start.

### Add an aggregation to an existing metric

Example: make `response_time.p95` scorable. Locust provides p95, but it is
currently mapped only as supporting evidence.

1. Domain: add `p95: float | None = None` to `MetricSummary` in
   `src/domain/gates/performance/performance_gate.py`.
2. Mapping model: add `p95: Value | None` to `MetricSummaryMapping` in
   `src/configs/ingestion/html_mapping.py`.
3. Mapping YAML: in `<config-dir>/ingestion/locust.yaml`, map `p95` for the run
   and for each transaction (move it out of `supporting_evidence`). Every
   other mapping of the gate must state it too, `null` if absent.
4. Measurements: add `"p95"` to `response_time` in `supported` in
   `src/domain/gates/performance/measurements.py`. `_read` reads the
   aggregation by field name, so it needs no change.
5. Tests: `tests/domain/gates/performance/test_measurements.py`,
   `tests/adapters/outbound/test_html_report.py`.
6. Delete `<config-dir>/data/kb` (or the SQLite file) and import again: reports stored
   earlier lack the new measurements.

### Add a new metric to an existing gate

Example: a `cpu_usage` metric for `performance` (ADR 0012 mentions it as a
future two-sided range).

1. **ADR first**: state what one measurement is (per transaction, test or
   run), its weight and exclusions, unit, target and threshold. Get it
   approved (AGENTS.md).
2. **Domain**: add the fields to the gate's dataclasses
   (`src/domain/gates/<gate>/<gate>_gate.py`).
3. **Mapping**: add the matching fields to the mapping models in
   `src/configs/ingestion/html_mapping.py` and map them in every source YAML
   of that gate (`null` where a tool lacks the value; then the metric is
   `unknown` for that source's reports).
4. **Measurements**: in `src/domain/gates/<gate>/measurements.py`, return a
   `Measurement(source, path, value, unit, weight)` list for the metric and
   add it with its aggregations to `supported`. The functionality gate's
   `functionality_measure` ignores the metric name today, so a second
   functionality metric needs a `match metric` there.
5. **Targets**: add an entry to `<config-dir>/gates/<gate>/<gate>_gate.yaml`; it
   is required, startup fails without it.
6. **Tests**: `tests/domain/gates/<gate>/test_measurements.py`,
   `tests/configs/ingestion/test_html_mapping.py`,
   `tests/adapters/outbound/test_html_report.py` and
   `tests/configs/gates/test_targets.py`.
7. **Re-import**: delete the store and start again.

Scoring, stores, ontology and agent tools need no change: they handle any
metric a gate's `supported` lists. Run the checks in
[Adding a gate type](add_gate.md#11-verify).
