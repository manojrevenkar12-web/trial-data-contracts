# 2. One dbt project, DuckDB in the lab and CI, Snowflake in production

## Context
The posting's warehouse is Snowflake; the lab needs to build the marts thousands of times without an account.

## Decision
One dbt project. Dialect differences (date parsing, date arithmetic) live in three macros keyed on `target.type`.
The lab renders the models with the same Jinja functions dbt provides and runs them in DuckDB. CI runs the real
`dbt build` on a lab-loaded DuckDB file, and renders every model for Snowflake and parses it with sqlglot.

## Consequences
The numbers in the README come from the SQL that would ship. Snowflake-only features (Cortex, VECTOR types, dynamic
tables) are not exercised; parse checks catch syntax, not semantics.
