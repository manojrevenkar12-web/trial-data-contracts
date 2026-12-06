"""Checks deliveries against their data contract (contracts/*.yml). Code decides; nothing here is a model.

A violation is reported per file, rule and column with the number of rows that break it. Deliveries are atomic: the
pipeline either loads a file whole or holds it back whole, so a contract never half-loads a file. Checks are
vectorised over a week's files at once; the result is the same as checking each file alone."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Violation:
    rule: str      # missing_column | required | pattern | enum | date_format | range | type
    column: str
    rows: int

    def __str__(self) -> str:
        return f"{self.column}: {self.rule} ({self.rows} rows)"


def validate_batch(frames: list[tuple[str, pd.DataFrame]], contract: dict, studies: set[str],
                   extra_patterns: dict[str, list[str]] | None = None) -> dict[str, list[Violation]]:
    """`frames` is [(file id, frame)]. `extra_patterns` holds patterns added by a contract change (e.g. a new
    country's site codes) on top of the contract file's own."""
    extra_patterns = extra_patterns or {}
    spec = contract["columns"]
    out: dict[str, list[Violation]] = {fid: [] for fid, _ in frames}
    missing: dict[str, set[str]] = {}
    parts = []
    for fid, df in frames:
        gone = {c for c, r in spec.items() if c not in df.columns}
        for c in sorted(gone):
            if spec[c].get("required"):
                out[fid].append(Violation("missing_column", c, len(df)))
        missing[fid] = gone
        if len(df):
            parts.append(df.reindex(columns=list(spec)).assign(_f=fid))
    if not parts:
        return out
    big = pd.concat(parts, ignore_index=True)
    fids = big["_f"]
    for col, rule in spec.items():
        lacking = [f for f, g in missing.items() if col in g]
        present = ~fids.isin(lacking)
        s = big[col].astype("object")
        blank = s.isna() | (s.astype(str).str.strip() == "")
        v = s.where(~blank, "").astype(str)
        checks: list[tuple[str, pd.Series]] = []
        if rule.get("required"):
            checks.append(("required", blank & present))
        if "pattern" in rule:
            ok = v.str.fullmatch(rule["pattern"])
            for extra in extra_patterns.get(col, []):
                ok = ok | v.str.fullmatch(extra)
            checks.append(("pattern", ~blank & ~ok.astype(bool)))
        enum = rule.get("enum") or (sorted(studies) if rule.get("enum_from") == "studies" else None)
        if enum is not None:
            checks.append(("enum", ~blank & ~v.isin(enum)))
        if rule.get("type") == "date":
            parsed = pd.to_datetime(v.where(~blank, None), format=rule["format"], errors="coerce")
            checks.append(("date_format", ~blank & parsed.isna()))
        if rule.get("type") == "integer":
            n = pd.to_numeric(v.where(~blank, None), errors="coerce")
            checks.append(("type", ~blank & n.isna()))
            lo, hi = rule.get("min", -1e18), rule.get("max", 1e18)
            checks.append(("range", ~blank & n.notna() & ((n < lo) | (n > hi))))
        for name, mask in checks:
            if mask.any():
                for fid, cnt in fids[mask].value_counts().items():
                    out[fid].append(Violation(name, col, int(cnt)))
    return out


def validate(df: pd.DataFrame, contract: dict, studies: set[str], extra_patterns: dict[str, list[str]] | None = None,
             ) -> list[Violation]:
    """One file."""
    return validate_batch([("file", df)], contract, studies, extra_patterns)["file"]


def columns(contract: dict) -> list[str]:
    return list(contract["columns"])
