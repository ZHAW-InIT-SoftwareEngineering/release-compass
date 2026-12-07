# Report sources

A **source** is a test tool's HTML report format. Each source has one
mapping YAML that turns one HTML file into exactly one gate (ADR 0011). A
**report** combines one file per gate type (ADR 0018); see the
[glossary](README.md#glossary).

## Supported sources

| Source | Tool and file | Fills gate | JSON in the HTML | Timestamp | Item key |
| --- | --- | --- | --- | --- | --- |
| `locust` | Locust load-test HTML report | `performance` | script assignment `window.templateArgs` | `end_time` | transaction `name` |
| `mochawesome` | Mochawesome HTML report, e.g. from Cypress | `functionality` | attribute `data-raw` | `stats.end` | test `fullTitle` |

Mappings: [`<config-dir>/ingestion/locust.yaml`](../../tests/example_sut/config_dir/ingestion/locust.yaml),
[`<config-dir>/ingestion/mochawesome.yaml`](../../tests/example_sut/config_dir/ingestion/mochawesome.yaml).
Only the `.html` files are read; the `.json` files next to the Cypress
examples are not used.

What each source provides:

- **locust**: for the whole run (`Aggregated` row) and per transaction:
  response time (mean, p50, p90, max; min, p95, p99 as evidence only),
  request counts and failure rate, and throughput (`total_rps`). Locust
  provides no NFR targets or violation data; those fields are `null`.
- **mochawesome**: summary counts (tests, passed, failed, pending, skipped)
  and one result per test: state, duration, and the error object as
  evidence. Suites nested to any depth are flattened.

The item key must be unique within a file and stable across runs, because
`compare_gate` matches measurements of two reports by it.

## Ingesting reports

How to add a report is in the README:
[Adding a report](../../README.md#adding-a-report). In short: put the files
under `data/raw/reports/`, add one entry per report to `data.reports` in
`<config-dir>/application/local.yaml` with one `{path, source}` per gate, and
start the agent.

What happens at startup (`src/application/use_cases/import_reports.py`):

1. Each configured report's files are hashed. The sorted file hashes give
   the report's fingerprint. A fingerprint that is already stored reuses the
   stored report and its ID (ADR 0008, ADR 0018).
2. Each new file is parsed by `HTMLReport` (`src/adapters/outbound/html_report.py`)
   with its source's mapping: the extractor pulls out the embedded JSON, and
   the mapping builds the timestamp and the domain gate from it.
3. The gate a file fills must be the gate type it is configured under,
   otherwise the import fails.
4. The report's timestamp is the latest one among its files, else the
   configured fallback (ADR 0009). A report older than the latest stored
   report is rejected as backdated.
5. The store saves the report and, for every supported metric and
   aggregation, the gate's measurements
   ([Gates and metrics](gates_and_metrics.md)).
6. Reports not yet assessed in the current assessment version are scored.

Any error (missing key, duplicate item key, a file changing during import)
stops the import and names the file and source.

## Mapping file

Schema: `src/configs/ingestion/html_mapping.py`. Every key of the target
model must be stated; `null` says explicitly that the source does not
provide a value. Field names equal the domain dataclass fields they fill
(`src/domain/gates/<gate>/<gate>_gate.py`).

```yaml
extractor:            # where the JSON sits in the HTML
  kind: js_assignment # window.x = {...};  or  kind: attribute
  variable: window.templateArgs   # or  attribute: data-raw

report:               # timestamp; both null if the file has none
  generated_at_date: { transform: date_of, args: [end_time] }
  generated_at_time: { transform: time_of, args: [end_time] }

gates:
  <gate>:             # exactly one registered gate type
    <field>: <value>
```

A **value** is one of:

| Form | Example | Meaning |
| --- | --- | --- |
| path | `stats.passes` | Value at this path in the JSON |
| `{const: …}` | `{ const: ms }` | Fixed value |
| `{transform: …, args: […]}` | `{ transform: percent, args: [num_failures, num_requests] }` | Computed value |
| `null` | `target_nfr: null` | Source does not provide this field |

**Collections** build one domain object per list element:

```yaml
tests:
  for_each: results..tests   # path to a list
  key: fullTitle             # dict key of each item; must be unique
  item:                      # mapping of one element; paths relative to it
    name: fullTitle
    ...
```

`supporting_evidence` is a free dict of values kept for the agent to
explain results; it is not scored. Map whole objects there (e.g.
`error: err`) when single fields may be missing.

**Path syntax** (`src/adapters/outbound/json_path.py`):

| Syntax | Meaning |
| --- | --- |
| `a.b`, `a[0]` | Key, list index |
| `["key.with.dots"]` | Key with special characters |
| `[field=value]` | The single list item whose `field` equals `value` |
| `[field!=value]` | All list items whose `field` differs |
| `..name` | Every `name` key at any depth, lists joined |
| `$.path` | Resolve from the document root instead of the current item |
| `[field=@path]` | Compare with a value of the current item |

A missing key is an error, not `null`.

**Transforms**: `subtract(a, b)`, `percent(part, whole)`,
`seconds_between(start, end)`, `date_of(timestamp)`, `time_of(timestamp)`.
Timestamps are converted to UTC.

## Adding a new report source

Example: a JUnit or Playwright report for `functionality`, or a JMeter or k6
report for `performance`. For a source that fills a **new** gate type,
follow [Adding a gate type](add_gate.md) instead.

1. **Inspect the HTML.** Find the embedded JSON and check that an existing
   extractor can read it (`js_assignment` or `attribute`). Find the
   timestamp and a unique, stable key per item (transaction or test).
   Collect real files of passing and failing runs.
2. **Write `<config-dir>/ingestion/<source>.yaml`.** Copy the mapping of the
   gate's existing source and replace the paths. State every field; use
   `null` where the tool has no value. Units must match the gate's targets
   (e.g. `ms`, `%`), otherwise the metric becomes `unknown`.
3. **Register it** in `<config-dir>/application/local.yaml` under
   `ingestion.mappings` and use the source name in `data.reports`.
4. **Test it.** Add the mapping to the load tests in
   `tests/configs/ingestion/test_html_mapping.py` and an ingestion test with
   a real file in `tests/adapters/outbound/test_html_report.py`. Run the
   checks listed in [Adding a gate type](add_gate.md#11-verify).

No code changes are needed, unless:

- **The JSON sits elsewhere** (e.g. a `<script type="application/json">`
  block, or no JSON at all): add an extractor model to the `Extractor` union
  in `html_mapping.py` and a case in `_extract` in `html_report.py`.
- **A value needs new arithmetic**: add the transform to
  `TRANSFORM_ARITY`, the `Transform` literal (`html_mapping.py`) and
  `_TRANSFORMS` (`html_report.py`).
- **The file is not HTML** (e.g. JUnit XML): this needs a new adapter
  implementing `ReportIngestionPort`
  (`src/application/ports/outbound/report_ingestion.py`), wired in
  `src/chat_session.py` next to `HTMLReport`; propose an ADR first.
