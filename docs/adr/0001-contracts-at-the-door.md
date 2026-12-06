# 1. Data contracts at the door, files atomic

## Context
Vendor files fail in ways that load cleanly into a schema-on-read pipeline: day-first dates parse as month-first,
a renamed column arrives as nulls, a new site-code format joins nothing. Each one changes the counts an agent reads,
silently, until someone notices.

## Decision
Every delivery is checked against a versioned contract per feed (`contracts/*.yml`) before load. A file that breaks
it is held back whole in quarantine and its owner alerted; a corrected resend replaces it by file id. A contract
change replays what it held back.

## Consequences
Problems are found the day they arrive. The cost is that a contract that does not know a legitimate change (a new
country's code format) holds back good files until the contract is updated; the report counts those files.
The ablation "alerts but still loads" isolates what holding back buys beyond alerting.
