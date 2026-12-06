# SKILLS.md

Repeatable tasks in this repository.

## Add a vendor feed
1. Write `contracts/<feed>.yml` (columns, types, patterns, primary key, owner, `on_violation`).
2. Generate it in `src/tdc/world/trials.py` and add its raw table in `Pipeline.__init__`.
3. Add a staging model in `warehouse/models/staging` and its source in `models/sources.yml`.
4. Add contract tests in `tests/test_contracts.py`; run `tdc snowflake-sql`.

## Add an incident kind
1. Describe it in `configs/world.yml` under `dev` or `heldout`, and apply it in `Trials._render` or `deliveries`.
2. Decide which check notices it and emit a `Signal`; map the rule in `sim.RULE_TO_KIND`.
3. Say whether a fix exists (`sim.FIXABLE`) and what it does.
4. Test the corruption and the detection; add it to `INCIDENTS` in `lab/report.py`.

## Change a dbt model
1. Edit the SQL; keep dialect-specific SQL in `macros/portable.sql`.
2. `pytest -q tests/test_pipeline.py`, `tdc snowflake-sql`, then `tdc land` and `dbt build`.
3. If the held-out lock exists, this changes a decision file: say so in `docs/HELDOUT_LOG.md`.

## Re-run the study and refresh the README
`tdc dev && tdc report`, commit `reports/`, `README.md` and `web/public/data/report.json` together.

## Take console screenshots
`cd web && npm run build && npx vite preview --port 4317`, then the Playwright script in `docs/screenshots/README.md`.
