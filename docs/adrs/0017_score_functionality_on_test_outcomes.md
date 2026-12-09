# 17. Score the functionality gate on test outcomes

Date: 2026-11-25

## Status

Accepted

## Context

A report gains a second gate: functional end-to-end tests (Cypress/Mocha,
Mochawesome reports) next to the Locust performance gate. Scoring is
gate-agnostic (ADR 0012); the new gate needs measurements and a target.

## Decision

- Gate type `functionality`. One Mochawesome report fills one
  `FunctionalityGate`: summary counts (tests, passed, failed, pending,
  skipped) and one result per test, keyed by its unique full title (state,
  duration, error as supporting evidence).
- One metric, `test_outcomes`, scored per test: value 100 if passed, 0 if
  failed, unit `%`, weight 1. The score is the share of executed tests that
  pass.
- Pending and skipped tests get weight 0: recorded, not scored. A run with
  no executed test makes the metric unknown; it never passes.
- Target and threshold are configured like performance metrics:

```yaml
test_outcomes:
  target: { aggregation: pass_rate_percent, unit: "%", min: 100, max: null }
  score: 1.0  # adjustable: share of executed tests that must pass
```

- Test duration is supporting evidence only; latency belongs to the
  performance gate.

## Alternatives

- **Score per spec file, weighted by test count.** Rejected: coarser, and a
  failing test could not be named.
- **Count pending/skipped tests as failures.** Rejected for the POC: skipping
  is a test-suite decision, not a system failure. The counts stay in the
  evidence.
- **Score duration.** Rejected: it would duplicate the performance gate.

## Consequences

`score_metric` is reused unchanged. Failing tests appear by name in the
evidence; like all supporting evidence, error messages are not stored. The threshold is configurable per assessment
version; changing it creates a new version (ADR 0013).
