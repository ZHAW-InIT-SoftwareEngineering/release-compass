# 18. Build one report from several source files

Date: 2026-11-25

## Status

Accepted; amends 0008 and 0009

## Context

A report is one evaluated system state and can contain several gates
(ADR 0005). Each tool writes its own file: Locust for performance, Mochawesome
for functionality. With one file per report, no report holds every required
gate, so none passes and there is no report baseline.

## Decision

- One source file fills exactly one gate. A report is built from one or more
  source files, at most one per gate type.
- Each `data.reports` entry in the application config states the report's
  gates and, per gate, its file:

```yaml
- gates:
    performance: { path: …/Locust_…_Original.html, source: locust }
    functionality: { path: …/Cypress_…_Original.html, source: mochawesome }
```

- Identity: SHA-256 over the sorted per-file SHA-256 hashes. Adding,
  removing or changing one input gives a new report. Identical input sets
  reuse the stored report, as in ADR 0008. `source_paths` lists all inputs.
- Timestamp: each input supplies a complete timestamp (ADR 0009); the report
  uses the latest one. Configured timestamps stay a per-report fallback.
- An input whose mapping yields another gate type than configured is
  rejected.
- Required gates are the configured gate types; a report missing one cannot
  pass (ADR 0005 unchanged).

## Alternatives

- **One file per report, required gates per report.** Rejected: a Locust-only
  report could pass while the functional tests of the same system fail.
- **Pair files automatically by time window.** Rejected: implicit; runs of
  one system state can be days apart.
- **Hash the concatenated bytes.** Rejected: depends on input order.

## Consequences

Report pairing is explicit in configuration. Fingerprints of existing stores
change, so stores must be imported again. The backdating check (ADR 0008)
uses the combined timestamp. The ontology's `Report` comment changes from
one HTML source to one or more.
