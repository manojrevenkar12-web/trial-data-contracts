"""Renders every dbt model for Snowflake and parses it with sqlglot's Snowflake dialect, so a model that would not
compile on the production target fails CI before anyone runs it there."""
from __future__ import annotations

import sys
from pathlib import Path

from ..paths import ROOT
from . import runner


def snowflake_sql(out: str = "artifacts/snowflake") -> int:
    import sqlglot

    d = Path(out) if Path(out).is_absolute() else ROOT / out
    d.mkdir(parents=True, exist_ok=True)
    bad = 0
    for m in runner.models():
        sql = runner.render(m, {}, target="snowflake")
        (d / f"{m.name}.sql").write_text(sql + "\n", encoding="utf-8")
        try:
            sqlglot.parse_one(sql, read="snowflake")
        except sqlglot.errors.ParseError as e:
            bad += 1
            print(f"{m.name}: {e}", file=sys.stderr)
    print(f"{len(runner.models()) - bad} of {len(runner.models())} models parse as Snowflake SQL", file=sys.stderr)
    return 1 if bad else 0
