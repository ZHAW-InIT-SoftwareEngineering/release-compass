# Adding a gate type

Step-by-step guide for adding a new gate type, such as `security`. The
worked example is the functionality gate (Mochawesome/Cypress reports,
ADR 0017), added next to the performance gate (Locust, ADR 0012).

- Only a new tool for an existing gate:
  [Report sources](report_sources.md#adding-a-new-report-source).
- Only a new metric for an existing gate:
  [Gates and metrics](gates_and_metrics.md#adding-a-metric).

## Concepts

See also the [glossary](README.md#glossary).

- A **report** is one evaluated system state. It holds one **gate run** per
  gate type, and each gate run comes from exactly one source file
  (ADR 0018).
- A **source** (e.g. `locust`, `mochawesome`) is an HTML format. Its mapping
  YAML turns one file into one gate (ADR 0011).
- Scoring is gate-agnostic (`src/domain/scoring.py`, ADR 0012). A gate only
  provides **measurements**: `Measurement(source, path, value, unit, weight)`.
  Each measurement passes if its value is inside the target range. The
  metric's score is the weighted share of passing measurements. A weight of
  `0` excludes a measurement; a value or weight of `None` makes the metric
  `unknown`.
- Required gates are the keys of `gates` in `<config-dir>/application/local.yaml`.
  A report passes only if every required gate is present and passes
  (ADR 0005).

## Steps

### 0. Decide and record

Write an ADR proposal and get it approved before you write any code
(AGENTS.md; 3000-character limit). It must state:

- the metric(s) and what one measurement is (per test, per transaction, or
  per run);
- the weight of each measurement and which ones are excluded;
- the target and the threshold (`score`).

Example: [ADR 0017](../adrs/0017_score_functionality_on_test_outcomes.md).

### 1. Inspect the source data

- Find out where the JSON sits in the HTML: a script assignment
  (`kind: js_assignment`, e.g. Locust's `window.templateArgs`) or an
  attribute (`kind: attribute`, e.g. Mochawesome's `data-raw`).
- Find the timestamp, the nesting, and a key that is **unique and stable
  across runs**. That key becomes the measurement `source`, and
  `compare_gate` matches measurements across reports by it. Mochawesome uses
  `fullTitle`; Locust uses the transaction `name`.
- Note which fields can be missing or empty. For example, a passing
  Mochawesome test has `err: {}`.
- Collect real examples of both passing and failing runs. Fixtures cover
  whatever the real data lacks (e.g. skipped tests).

### 2. Domain model

`src/domain/gates/<gate>/<gate>_gate.py`: a `<Name>Gate(Gate)` dataclass and
its parts. Use plain field names; the mapping models copy them exactly.
Example: `FunctionalityGate(test_outcomes, tests: dict[str, TestCaseResult])`.

### 3. Measurements

`src/domain/gates/<gate>/measurements.py`:

- `<gate>_measure(gate) -> Measure`. It returns the measurements for
  `(metric, aggregation)`, sorted by source.
- `KIND = GateKind(name, gate, read, supported)` (`src/domain/gates/gate.py`):
  - `name="<gate>"`: the name used in configs, stores and tools.
  - `gate=<Name>Gate`, `read=<gate>_measure`.
  - `supported={metric: (aggregation, ...)}`: what a target may name.
    `GateKind.measure` rejects anything else, so `read` need not check.

Example: one measurement per test, `value` 100/0, unit `%`, weight 1, and
weight 0 for pending and skipped tests.

### 4. Registry

`src/domain/gates/registry.py`: add `<gate>.KIND` to the tuple behind
`GATE_KINDS`.
This registers the gate in both stores, in `gate_class` (ingestion), in
`build_assessment_service`, and in `compare_gate`.

### 5. Targets

`<config-dir>/gates/<gate>/<gate>_gate.yaml` needs one entry per metric in
`supported`; `check_targets` rejects anything missing or extra.

```yaml
metrics:
  test_outcomes:
    target: { aggregation: pass_rate_percent, unit: "%", min: 100, max: null }
    score: 1.0
```

### 6. Mapping models

`src/configs/ingestion/html_mapping.py`:

- Add a `<Name>GateMapping` plus models for its parts. Field names must
  equal the domain fields. Every field is required; use `Value | None` where
  the source may not provide a value.
- Add the field `<gate>: <Name>GateMapping | None = None` to `GateMappings`.
  The field name must equal `KIND.name`; a test checks this.

### 7. Mapping YAML for the source

`<config-dir>/ingestion/<source>.yaml` has `extractor`, `report` (the timestamp)
and `gates: {<gate>: …}`, with exactly one gate. For the path syntax, see
`src/adapters/outbound/json_path.py`:

- `a.b[0]`, `["key.with.dots"]`, `[field=value]`, `[field!=value]`;
- `$.` resolves from the root, and `@path` refers to the current item;
- `..name` collects a key at any depth, e.g. `results..tests` for
  Mochawesome's nested suites;
- transforms: `subtract`, `percent`, `seconds_between`, `date_of`, `time_of`.

A missing key is an error. Map whole objects into `supporting_evidence`
(e.g. `error: err`) instead of fields that may be absent. Duplicate keys in a
`for_each` are rejected. A new transform needs entries in `TRANSFORM_ARITY`,
the `Transform` literal and `_TRANSFORMS` (`html_report.py`).

Example: [`<config-dir>/ingestion/mochawesome.yaml`](../../tests/example_sut/config_dir/ingestion/mochawesome.yaml).

### 8. Application config

In `<config-dir>/application/local.yaml`:

- `ingestion.mappings`: `<source>: <config-dir>/ingestion/<source>.yaml`;
- `gates`: `<gate>: <config-dir>/gates/<gate>/<gate>_gate.yaml`;
- `data.reports`: add `<gate>: {path, source}` under each report's `gates`.

Adding a file to an existing report changes the report's fingerprint, so it
imports as a new report. Its old timestamp then makes the import fail as
backdated. Delete `<config-dir>/data/kb` (or the SQLite file) and import again.

### 9. Stores, ontology, harness

Usually nothing to change. Both stores keep exactly what
`gate_measurements` yields, keyed by `gate_type`, and SPARQL/SQL rules are
gate-agnostic. Check that the ontology terms still fit (`source_name`,
`weight`, `field_path`). If a new term is needed, change
`ontology/release-compass.ttl`, both stores,
`tests/ontology/test_release_compass.py` and
`docs/implementation/ontology/release-compase-ontology.md` together.

### 10. Tests (mirror the source paths)

| Test | Covers |
| --- | --- |
| `tests/domain/gates/<gate>/test_measurements.py` | values, weights, exclusions, score and threshold |
| `tests/domain/gates/test_registry.py` | `gate_kind`, `gate_class`, measurements |
| `tests/configs/ingestion/test_html_mapping.py` | mapping fields ⊆ domain fields, YAML loads |
| `tests/adapters/outbound/test_html_report.py` | real report ingested, failing items found |
| `tests/application/use_cases/test_assess_reports.py` | report outcome with several gates, both stores |
| `tests/integration/test_report_lifecycle.py` | real files → import → assess → tools |
| `tests/test_chat_session.py` | config wiring |

### 11. Verify

```bash
uv run python -m unittest
uv run ruff check . && uv run ruff format --check .
uv run ty check
```

Then import all configured reports into a scratch store and check each
outcome before starting the chat.

## Adding only a new source for an existing gate

Follow steps 1, 7 and 8 only, e.g. a JUnit mapping for `functionality`. See
[Report sources](report_sources.md#adding-a-new-report-source).
