# 11. Config-driven HTML ingestion

## Status
Accepted; supersedes 0002 adapter; amended by 0018

## Decision
One HTML adapter. Per-source YAML maps embedded JSON to domain models; every field explicit, null if absent. Reports name their source. A source YAML maps to exactly one gate type, in a section named after it (`gates: {performance: …}`).

## Consequences
New source: YAML only. New gate type: domain gate, registry entry and mapping model.
