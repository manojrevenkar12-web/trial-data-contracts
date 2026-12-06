"""The enrolment early-warning agent. Code decides which studies are at risk and which sites have stalled, from the
governed marts; the model only drafts the narrative, and the grounding check stops a narrative that states a number
its payload does not contain.

Nowcast: when a country's feed is stale, its randomisations since the last accepted delivery are estimated from its
rate before the gap, and its sites are reported as "data late" rather than as stalled."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pandas as pd

from ..world.trials import at_risk

NUM = re.compile(r"\d+")


@dataclass
class Estimates:
    studies: dict[str, dict]                   # study -> randomised, recent, target, lpi_day, at_risk, by_country
    stalled: set[tuple[str, str]]              # (study, site code as the pipeline knows it)
    late_countries: dict[str, int] = field(default_factory=dict)


def from_pipeline(pipe, day: int, design: dict, A: dict, rw: int, stale: dict[str, int]) -> Estimates:
    nowcast = design["freshness"] and bool(stale)
    se = pipe.q("select study_id, country, randomised, recent from mart_study_enrolment")
    dim = pipe.q("select study_id, target_n, lpi_day from dim_study").set_index("study_id")
    if nowcast:
        f = pipe.q("select study_id, country, rand_date from fct_randomisations")
        f["d"] = (pd.to_datetime(f["rand_date"]) - pd.Timestamp("2026-01-05")).dt.days
    studies: dict[str, dict] = {}
    for sid in dim.index:
        g = se[se["study_id"] == sid]
        by = {c: float(n) for c, n in zip(g["country"], g["randomised"], strict=True)}
        recent = {c: float(n) for c, n in zip(g["country"], g["recent"], strict=True)}
        if nowcast:
            for c, last in stale.items():
                h = f[(f["study_id"] == sid) & (f["country"] == c)]
                rate = float(((h["d"] > last - rw) & (h["d"] <= last)).sum()) / rw if last >= 0 else 0.0
                by[c] = by.get(c, 0.0) + rate * (day - max(last, 0))
                recent[c] = rate * rw
        n, r = sum(by.values()), sum(recent.values())
        tgt, lpi = int(dim.loc[sid, "target_n"]), int(dim.loc[sid, "lpi_day"])
        studies[sid] = {"randomised": n, "recent": r, "target": tgt, "lpi_day": lpi, "by_country": by,
                        "at_risk": at_risk(n, r / rw, tgt, lpi, day, A)}
    sites = pipe.q("select study_id, current_code, country, activation_date, last_rand_date from mart_site_enrolment "
                   "where status = 'ACTIVE'")
    stalled = set()
    for s in sites.itertuples():
        act = _day(s.activation_date)
        if act is None or act > day - A["alerts"]["site_min_active_days"]:
            continue
        if design["freshness"] and s.country in stale:
            continue
        last = _day(s.last_rand_date)
        if last is None or last <= day - A["alerts"]["site_stall_days"]:
            stalled.add((s.study_id, s.current_code))
    return Estimates(studies, stalled, dict(stale) if design["freshness"] else {})


def _day(x) -> int | None:
    if x is None or pd.isna(x):
        return None
    return int((pd.Timestamp(x) - pd.Timestamp("2026-01-05")).days)


def narrative(study: str, e: dict, day: int, rw: int, r) -> tuple[str, set[int]]:
    """What the model drafts for one alert, and the numbers its payload holds."""
    n, tgt, lpi = round(e["randomised"]), e["target"], e["lpi_day"]
    rate = e["recent"] / rw
    proj = round(day + (tgt - n) / rate) if rate > 0 else None
    payload = {n, tgt, lpi, round(e["recent"]), rw, int(re.sub(r"\D", "", study) or 0)} | \
        ({proj} if proj is not None else set())
    text = (f"{study}: {n} of {tgt} participants randomised, {round(e['recent'])} in the last {rw} days. "
            + (f"At this pace the last participant is in on day {proj}, against a plan of day {lpi}."
               if proj is not None else f"No randomisations in the last {rw} days; plan is day {lpi}."))
    return text, payload


def invent(text: str, r) -> str:
    """A drafted narrative that states a number its payload does not hold (e.g. a rounded or remembered figure)."""
    nums = NUM.findall(text)
    if not nums:
        return text
    k = nums[int(r.integers(0, len(nums)))]
    return text.replace(k, str(int(k) + int(r.integers(5, 60))), 1)


def grounded(text: str, payload: set[int]) -> bool:
    return all(int(x) in payload for x in NUM.findall(text) if not x.startswith("0"))
