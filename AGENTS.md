# AGENTS.md

Governed clinical-trial data for an enrolment early-warning agent, and the simulated trial network that measures it.

## Invariants

1. **Code decides; the model drafts.** At-risk studies and stalled sites are decided by code from the marts. A model
   writes narratives and maps questions to governed metrics; it never computes a count or decides an alert.
2. **Nothing AI-facing holds a raw identifier.** Participant IDs are keyed hashes, birth dates are years and free
   text is redacted before load. The agent's role reads marts only.
3. **Deliveries are atomic.** A file that breaks its contract is held back whole, never half-loaded. A corrected
   resend replaces it by file id.
4. **One set of SQL.** The lab runs the dbt models' own SQL; dialect differences live only in
   `warehouse/macros/portable.sql`. Every model must render for Snowflake and parse with sqlglot.
5. **Settings live in config.** Numbers that describe the world, the agent, the model's behaviour, the people, the
   designs and the claims are in `configs/` and `contracts/`, not in code.
6. **Reports are generated.** `README.md` and `web/public/data/report.json` come from `tdc report`; CI fails if they
   differ from what the reports produce. Edit `docs/README.template.md` instead.
7. **Held-out runs once.** `tdc heldout --confirm` writes `reports/heldout.lock` with hashes of every decision file
   (`src/tdc/lab/lock.py`). Changing one afterwards fails `tdc check`. Failures go in `docs/HELDOUT_LOG.md`, not
   into retuned thresholds.
8. **Same luck for every design.** Randomness is keyed by seed and purpose (`rng_for`), so designs differ only by
   their switches.

## Commands

```bash
pip install -e ".[dev,dbt]"
ruff check src tests && pytest -q
tdc dev && tdc report && tdc check
tdc land && (cd warehouse && TDC_DUCKDB=../artifacts/warehouse.duckdb dbt build --profiles-dir .)
tdc snowflake-sql
cd web && npm ci && npx tsc -b && npm test && npm run build
```

Airflow DAG tests need Airflow 3 in their own environment: `pip install apache-airflow pytest && pytest orchestration/tests`.

## Conventions

- Python 3.11+, ruff (line length 120), type hints, no print in library code except progress to stderr.
- DuckDB results are always fully consumed (`fetchall()`); DuckDB 2 refuses new work on a connection otherwise.
- A new incident kind needs: the world change, the signal that detects it, its mapping in `sim.RULE_TO_KIND`, a
  test, and a row in the README template's incident list.
- Console: feature folders under `web/src/features`, tokens in `web/src/shared/theme.css`, every view handles
  loading, error and empty states. Each design has a colour and a shape; never colour alone.
- Commits: imperative subject, body says why.
