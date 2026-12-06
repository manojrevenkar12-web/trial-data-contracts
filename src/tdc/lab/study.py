"""Every design on every sample of a split, the same participants, files and incidents for each, then paired
comparisons (design minus design, sample by sample) with t-intervals over the samples."""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy import stats

from ..config import agent, lab, world
from ..world.trials import Trials
from .sim import run

PAIRED = ("wrong_alerts", "false_alerts", "missed_alerts", "false_site_alerts", "missed_site_alerts",
          "free_text_exposed", "late_flags",
          "count_error_pct", "count_error_max_pct", "wrong_protocol_days", "answer_accuracy", "defects_undetected",
          "days_to_detect", "identifiers_exposed", "ungrounded_shown", "rows_scanned", "analyst_hours", "cost_eur",
          "good_files_quarantined")


def designs(L: dict) -> dict:
    out = dict(L["designs"])
    for k, v in L["ablations"].items():
        d = dict(L["designs"][L["primary"]])
        d.update(v)
        out[k] = d
    return out


def run_seed(split: str, seed: int) -> dict:
    W, A, L = world(), agent(), lab()
    T = Trials(W, split, seed)
    out = {"seed": seed, "designs": {}}
    for name, d in designs(L).items():
        o = run(T, d, A, L, name)
        out["designs"][name] = o
        print(f"[{split}] seed {seed} {name:26s} wrong alerts {o['wrong_alerts']:3.0f} "
              f"site {o['false_site_alerts']:4.0f}"
              f" count err {100 * (o['count_error_pct'] or 0):5.1f}% answers {100 * (o['answer_accuracy'] or 0):5.1f}%"
              f" ids {o['identifiers_exposed']:5.0f} detect {o['defects_detected']}/{o['defects']}"
              f" cost €{o['cost_eur']:,.0f}", file=sys.stderr)
    return out


def _ci(x) -> dict:
    a = np.asarray([v for v in x if v is not None], dtype=float)
    if len(a) == 0:
        return {"mean": None, "lo": None, "hi": None, "n": 0}
    m = float(a.mean())
    if len(a) < 2:
        return {"mean": m, "lo": m, "hi": m, "n": 1}
    h = float(stats.t.ppf(0.975, len(a) - 1) * a.std(ddof=1) / np.sqrt(len(a)))
    return {"mean": m, "lo": m - h, "hi": m + h, "n": len(a)}


def _sub(a, b):
    return None if a is None or b is None else a - b


def aggregate(split: str, L: dict, runs: list[dict]) -> dict:
    names = list(runs[0]["designs"])
    metrics = list(runs[0]["designs"][names[0]])
    D = {n: {m: _ci([r["designs"][n].get(m) for r in runs]) for m in metrics} for n in names}
    prim, p = L["primary"], {}
    for other in ("nightly_etl", "llm_alone"):
        for m in PAIRED:
            p[f"{m}_vs_{other}"] = _ci([_sub(r["designs"][prim][m], r["designs"][other][m]) for r in runs])
    for k in L["ablations"]:
        for m in PAIRED:
            p[f"{k}.{m}"] = _ci([_sub(r["designs"][k][m], r["designs"][prim][m]) for r in runs])
    return {"split": split, "seeds": [r["seed"] for r in runs], "designs": D, "paired": p,
            "per_seed": {str(r["seed"]): r["designs"] for r in runs}}


def run_split(split: str) -> dict:
    L = lab()
    seeds = L["seeds"][split]
    workers = max(1, min(len(seeds), int(os.environ.get("TDC_WORKERS", os.cpu_count() or 1))))
    if workers == 1:
        runs = [run_seed(split, s) for s in seeds]
    else:
        with ProcessPoolExecutor(workers) as ex:
            runs = list(ex.map(run_seed, [split] * len(seeds), seeds))
    return aggregate(split, L, runs)
