# 4. A stale feed is "data late", not a slowdown

## Context
When a country's randomisation feed goes quiet, a naive pipeline reads the silence as zero randomisations and the
agent flags stalled sites and slowing studies that are fine.

## Decision
Vendors send a daily file per country, empty on a quiet day. A country with no accepted extract for 5 days is stale:
its sites are reported as "data late" rather than stalled, and its randomisations since the gap are nowcast from its
rate before it.

## Consequences
Fewer false alerts during an outage. A site that truly stalls during an outage is reported late, and the nowcast
under-reads a country that was still ramping up before the gap.
