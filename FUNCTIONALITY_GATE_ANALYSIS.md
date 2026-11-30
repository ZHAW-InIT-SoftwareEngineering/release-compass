# Functionality gate: analysis

Status: implemented with option A (ADR 0017, ADR 0018, ADR 0011 update); see
`docs/add_gate/ADD_GATE.md`. Decisions: per-test scoring, configurable
threshold (default `score: 1.0`), pending/skipped excluded, `.html` input,
Cypress-only scenarios imported as functionality-only reports. The analysis
below is kept as written before implementation. Ground truth:
`data/raw/reports/example_reports/TeaStoreReports` (`Cypress_Mocha/` and
`Locust/`, as of commit `765e575`).

The gate parts of the code are already mostly generic. The real problem is that
one imported file becomes one report, and a report only passes when it contains
every required gate.

## 1. What the reports contain

- **Format:** Mochawesome 7.1.4 (Mocha 7.0.1). Each `.html` stores its JSON in
  a `data-raw="…"` attribute, with the same data as the `.json` file next to
  it (checked for all 14 Cypress reports).
- **Content:** 4 spec files (`categories`, `navigation`, `shopping_cart`,
  `auth`), each with one nested suite, 23 tests. All 14 Cypress reports
  have the same 23 tests, and every `fullTitle` is unique, so it can serve
  as the measurement key.
- **Per test:** `title`, `fullTitle`, `state`
  (`passed`/`failed`/`pending`/`skipped`), `duration`, `err`.
- **Timestamp:** `stats.start` and `stats.end` give the run time.

### Scenarios

File names share a scenario suffix (`Cypress_TeaStore_Report_<scenario>` /
`Locust_TeaStore_Report_<scenario>`). That gives 10 scenarios with a run from
each tool and 4 with only a Cypress run:

| Scenario | Cypress (fail/23) | Locust (failed requests) | Start times (UTC) |
| --- | --- | --- | --- |
| `Original` | 0 | 0 | C 11-04 14:40, L 11-10 09:52 |
| `Original_Noise_1` | 0 | 0 | L 11-10 10:23, C 14:38 |
| `Original_Noise_2` | 0 | 0 | L 11-10 10:36, C 14:47 |
| `Original_Noise_3` | 0 (copy of `Noise_2`) | 0 | L 11-10 13:46, C 14:47 |
| `Original_Noise_4` | 0 | 0 | L 11-10 14:00, C 14:50 |
| `5sDelay_AddShopCart` | 0 | 0, avg 967 ms, max 5152 ms | C 11-11 15:22, L 15:28 |
| `1sDelay_AddShopCart` | 0 | 0, avg 207 ms | C 11-11 15:46, L 16:17 |
| `RandomDelay_AddShopCart` | 0 | 0, avg 169 ms | C 11-12 08:03, L 08:19 |
| `Delay_AddSpecificItemToCart` | 0 | 0, max 5353 ms | C 11-12 08:45, L 08:49 |
| `Navigation_Error` | 1 (`navigation`) | n/a | C 11-12 09:27 |
| `WrongTotalCost` | 3 (`shopping_cart`) | n/a | C 11-12 10:01 |
| `FailingLogin` | 5 (`navigation`, `shopping_cart`) | n/a | C 11-12 10:40 |
| `FailingAddPRodToCart` | 6 (`shopping_cart`) | n/a | C 11-12 10:52 |
| `Removed_AddCartFunction` | 6 (`shopping_cart`) | 46178 / 240000 (19.2 %) | C 11-12 12:32, L 12:35 |

What the data shows:

1. **The fail path now exists in real data.** 5 Cypress reports have failing
   tests, and every failure carries an `err.message` (Cypress
   `AssertionError … Timed out retrying after 4000ms`). There are still no
   `pending` or `skipped` tests, so those cases need test fixtures.
2. **The two gates catch different bugs.** In the delay scenarios Cypress
   passes all 23 tests while Locust latency rises. In the four Cypress-only
   bug scenarios only functionality fails. In `Removed_AddCartFunction` both
   gates fail. Whether the delay scenarios fail the performance gate depends on
   the current (dummy) targets (`p90 ≤ 3000 ms`, per transaction).
3. **Cypress duration follows the delay** (58.7 s for `5sDelay` against
   18–29 s otherwise), but it remains supporting evidence; latency is the
   performance gate's job.
4. **`Noise_2` and `Noise_3` (Cypress) are still byte-identical**, including
   their timestamps. With one file per report, the SHA-256 deduplication would
   fold `Noise_3` into `Noise_2`'s report.
5. **Start times within a scenario are close** (at most 31 minutes apart), except
   `Original` (Cypress ran 6 days earlier) and the noise runs (Cypress ran
   after all Locust noise runs). Importing files one per report in a mixed
   order is rejected as backdated (`import_reports.py:_reject_backdated_report`).
6. `local.yaml` lists only the 5 `Original*` Locust reports today.

## 2. What already supports a second gate

| Area | Status |
| --- | --- |
| Scoring (`src/domain/scoring.py`) | Generic. A gate only supplies `Measurement`s; three-valued, weighted scoring is reused as is (ADR 0012). |
| Gate registry (`src/domain/gates/registry.py`) | One new `GATE_KINDS` entry registers the gate for both stores and for `compare_gate`. |
| Stores (TurtleKB, SQLite schema, rules) | Everything is keyed by `gate_type`; no schema change needed. |
| Report outcome rule (`report_outcome.rq`) | Already right for this case: any failing gate fails the report; a pass needs every required gate. |
| `AssessmentService` | Already accepts a list of `GateDefinition`s. The assessment version hash includes every gate's targets. |
| HTML extraction | `AttributeExtractor` (`kind: attribute`) already handles `data-raw`. |
| Harness tools and system prompt | Generic. Only the `compare_gate` default `gate_type="performance"` is performance-specific. |

## 3. The core design problem: pairing performance and functionality evidence

Today one HTML file becomes one `Report`, and `HTMLReport.ingest` always builds
a single `PerformanceGate`.

ADR 0005 says a report passes only if every required gate is present and
passing. If `functionality` simply becomes a second required gate on
one-file reports:

- every Locust report is `unknown` (no functionality gate);
- a Cypress report is `fail` if a test fails, otherwise `unknown`;
- so no report ever passes, there is never a report baseline, and `cicd_tool`
  never dispatches.

| Option | Idea | Trade-off |
| --- | --- | --- |
| **A. One report from several files** (recommended) | A `data.reports` entry lists several files (e.g. `inputs: [{path, source: locust}, {path, source: cypress}]`) and becomes one `Report` with one gate per file. | Matches "a report is one release candidate with several gate runs", and the scenario names give the pairing directly. Needs config, import and fingerprint changes and one ADR. |
| B. Separate reports, required gates per report | Each file is its own report; only gates present are required. | Smallest change, but a Locust-only report would pass in the four bug scenarios where only functionality fails. Weakens ADR 0005. |
| C. Pair by time window | Group nearby Locust and Cypress reports automatically. | Implicit and fragile: `Original` is 6 days apart, the noise runs interleave. |

With option A, these need deciding:

- **Fingerprint:** a combined hash over the sorted file hashes, so adding or
  swapping one file gives a new report. This also keeps `Original_Noise_3` a
  report of its own, since its Locust file differs from `Noise_2`'s.
- **Timestamp:** the latest timestamp among the files. Sorted that way, the
  14 scenarios import in table order without a backdating rejection (`Noise_2`
  and `Noise_3` tie at 14:47:47, which the strict `<` check allows).
- **Cypress-only scenarios:** the 4 bug scenarios have no Locust run. As
  one-input reports they `fail` (correct), but a passing Cypress-only report
  would be `unknown`. Either accept that or get Locust runs for them.
- **Pairing in `local.yaml`:** one entry per scenario, matched by name.

## 4. What to add or change, by layer

### Domain

- New `src/domain/gates/functionality/functionality_gate.py`: a
  `FunctionalityGate(Gate)` with summary counts (tests, passes, failures,
  pending, skipped) and per-test results (name, suite/spec, state, duration,
  error message).
- New `src/domain/gates/functionality/measurements.py` with
  `GATE_TYPE = "functionality"`, `SUPPORTED`, and a `functionality_measure`.
  Suggestion:
  - one measurement per test, keyed by `fullTitle`, value 100 if passed and 0
    if failed, unit `%`, weight 1;
  - pending/skipped tests get weight 0, so they are excluded;
  - target `{aggregation: pass_rate_percent, unit: "%", min: 100, max: null}`
    with `score: 1.0`, meaning every test must pass.

  This reuses `score_metric` unchanged, and failing tests appear by name with
  their `err.message` in `explain_outcome` (e.g. `WrongTotalCost`: three cart
  tests expecting `Total: $…`). Duration stays supporting evidence and is not
  scored, so it doesn't overlap the performance gate.
- `registry.py`: add the `FunctionalityGate` entry.
- `scoring.py:_assess` uses the reason "No observations" for weight 0; make
  the wording gate-neutral.

### Configuration

- New `configs/gates/functionality/functionality_gate.yaml`, same format as
  the performance targets.
- New `configs/ingestion/cypress.yaml` (or `mochawesome.yaml`) using the
  `attribute` extractor with `data-raw`.
- `src/configs/ingestion/html_mapping.py`: `HtmlMappingConfig.performance_gate`
  is required today. It needs to become an optional mapping per gate type
  (e.g. `gates: {performance: …}` / `{functionality: …}`), plus a
  `FunctionalityGateMapping`. The Locust mapping moves to the new shape.
- `src/configs/application/local.py` and `local.yaml`: register the new
  mapping, allow several inputs per report (option A), and list the 14
  scenarios.

### Ingestion

- `src/adapters/outbound/html_report.py:165-168` hardcodes `PerformanceGate`.
  It needs a map from mapping key to gate dataclass, ideally from the registry.
- `src/adapters/outbound/json_path.py` can't flatten
  `results[] → suites[] → tests[]`: no `[*]` and no recursive descent.
  The example data nests only one level, but Mochawesome allows any depth, so
  this needs `[*]` flattening (plus recursion) or a dedicated `flatten`
  transform. Without it, `for_each` cannot list the tests.
- `import_reports.py`: with option A, the per-report fingerprint, timestamp and
  `source_paths` handling changes.

### Application and wiring

- `src/application/performance_assessment.py` is performance-only. It should
  become a generic builder taking `(gate_type, targets)` pairs and running
  `check_targets` against each gate's `SUPPORTED`.
- `src/chat_session.py:99` builds only the performance service, and
  `PERFORMANCE_CONFIG_PATH` is hardcoded. Both should be config-driven.

### Ontology and stores

- The `release-compass:Report` comment in `ontology/release-compass.ttl` says
  "(one HTML source)". With option A that changes.
- `metric_triples` stores the weight as `release-compass:request_count`. For
  tests that name is wrong; a neutral `weight` property (or a separate
  `test_count`) would fit both gates. Both stores must mirror the change.

### Harness

- `report_tools.py:106`: reconsider the default `gate_type="performance"`;
  making it required might be better.
- Optionally add one line to the system prompt naming both gate types.

### Tests (mirroring source paths)

- New: `tests/domain/gates/functionality/test_measurements.py`.
- Extended: `test_registry.py`, `test_html_mapping.py`, `test_html_report.py`,
  `test_json_path.py`, `test_import_reports.py`, `test_assess_reports.py`, both
  store tests, and `tests/integration/test_report_lifecycle.py`.
- Real reports cover pass (`Original`) and fail (`WrongTotalCost`,
  `Removed_AddCartFunction`). Fixtures are still needed for pending/skipped
  tests and deeper suite nesting.

### ADRs (propose and approve before writing; 3000-character limit each)

- New: "Functionality gate scored on test outcomes" (metric, weighting, how
  pending/skipped tests count).
- New, or an update to 0008/0013: "One report from several source files"
  (identity, fingerprint, timestamp, single-input reports). Touches ADR 0005,
  0006 and 0009.
- Update 0011: the mapping file has one section per gate type.

## 5. Open decisions

1. **Pairing:** option A (one report per scenario from several files), B, or C?
2. **Cypress-only scenarios:** import them as functionality-only reports
   (`fail` now, `unknown` if they ever pass), or add Locust runs for them?
3. **Pass rule:** all tests must pass (`score: 1.0`), or a threshold? Should
   pending/skipped tests be excluded or count as failing?
4. **Granularity:** one measurement per test (failures named precisely), or
   per spec file weighted by test count (like Locust transactions)?
5. **Duplicate:** keep Cypress `Noise_3` as a copy of `Noise_2` (harmless
   under option A), or re-run it?
6. **Input format:** parse the `.html` (consistent with ADR 0011) or allow the
   `.json`?
