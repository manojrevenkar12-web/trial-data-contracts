# 3. Pseudonymise before load, not at query time

## Context
Agents and models read what is in the warehouse. Masking at query time protects only the paths that apply it.

## Decision
Participant IDs become HMAC-SHA256 keys (salt outside the warehouse), birth dates are cut to the year and free text
is scanned and redacted before rows are inserted. A Snowflake masking policy on RAW is a second line; the agent's role
can read marts only.

## Consequences
Nothing AI-facing can leak a full birth date. The free-text scanner is rules, so new ways of writing identifiers get
past it; the scan's hits also detect the problem so the site can be retrained, and the held-out run measures the leak.
