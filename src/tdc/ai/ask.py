"""Questions study teams ask about enrolment and protocols, answered by each design and scored against the truth.

On the platform the model maps a question to a governed metric (it may pick the wrong one) or retrieves a protocol
passage from the vector index and reads it; the numbers come from the marts. Today an analyst answers from the
dashboards and the planning sheet. The model alone reads the raw files."""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..world.trials import rng_for

KINDS = {"country_count": 0.3, "study_count": 0.15, "screen_fail": 0.15, "target": 0.15, "min_age": 0.1,
         "stalled_count": 0.15}
TEXT = {
    "country_count": "How many participants have been randomised in {study} in {country}?",
    "study_count": "How many participants have been randomised in {study} so far?",
    "screen_fail": "What is the screen-failure rate in {study}?",
    "target": "What is the current target enrolment for {study}?",
    "min_age": "What is the minimum age for inclusion in {study}?",
    "stalled_count": "How many sites in {study} have stalled?",
}
TARGET = re.compile(r"(?:Target enrolment:|approximately)\s*(\d+)")
AGE = re.compile(r"aged\s+(\d+)\s+to")


@dataclass(frozen=True)
class Question:
    id: int
    day: int
    kind: str
    study: str
    country: str | None

    @property
    def text(self) -> str:
        return TEXT[self.kind].format(study=self.study, country=self.country)


def make(T, n: int, run_days: list[int]) -> list[Question]:
    r = rng_for(T.seed, "questions")
    kinds, w = list(KINDS), list(KINDS.values())
    out = []
    eligible = [d for d in run_days if d >= 28]
    settled = [d for d in run_days if d >= 84]   # rates need a few hundred decisions before they mean anything
    for i in range(n):
        k = str(r.choice(kinds, p=w))
        sid = str(r.choice(sorted(T.studies)))
        cs = sorted(T.sites.loc[(T.sites["study"] == sid) & ~T.sites["new_country"], "country"].unique())
        day = int(r.choice(settled if k == "screen_fail" else eligible))
        out.append(Question(i, day, k, sid, str(r.choice(cs)) if k == "country_count" else None))
    return out


def truth_answer(q: Question, truth: dict, T) -> float | None:
    s = truth["studies"][q.study]
    if q.kind == "country_count":
        return float(s["by_country"].get(q.country, 0))
    if q.kind == "study_count":
        return float(s["randomised"])
    if q.kind == "screen_fail":
        return truth["screen_fail"].get(q.study)
    if q.kind == "target":
        return float(s["target"])
    if q.kind == "min_age":
        return float(T.studies[q.study]["min_age"])
    if q.kind == "stalled_count":
        return float(sum(1 for k in truth["stalled"] if k.startswith(q.study + ":")))
    raise ValueError(q.kind)


def correct(q: Question, got: float | None, want: float | None) -> bool:
    if got is None or want is None:
        return got is None and want is None
    if q.kind in ("country_count", "study_count"):
        return abs(got - want) <= max(1.0, 0.02 * want)
    if q.kind == "screen_fail":
        return abs(got - want) <= 0.04
    if q.kind == "stalled_count":
        return abs(got - want) <= 1
    return round(got) == round(want)


def from_estimates(q: Question, est, sf: dict) -> float | None:
    s = est.studies.get(q.study)
    if s is None:
        return None
    if q.kind == "country_count":
        return s["by_country"].get(q.country, 0.0)
    if q.kind == "study_count":
        return s["randomised"]
    if q.kind == "screen_fail":
        return sf.get(q.study)
    if q.kind == "target":
        return float(s["target"])
    if q.kind == "stalled_count":
        return float(sum(1 for st, _ in est.stalled if st == q.study))
    return None


def wrong_slot(q: Question, est, sf: dict, r) -> float | None:
    """The model mapped the question to a neighbouring metric: another country, another study, another measure."""
    others = sorted(est.studies)
    alt = Question(q.id, q.day, q.kind, str(r.choice([s for s in others if s != q.study] or others)), q.country)
    if q.kind == "country_count":
        cs = [c for c in est.studies[q.study]["by_country"] if c != q.country]
        alt = Question(q.id, q.day, q.kind, q.study, str(r.choice(cs)) if cs else q.country)
    return from_estimates(alt, est, sf)


def read_passage(hits: list[dict], kind: str, r, err: float) -> float | None:
    rx = TARGET if kind == "target" else AGE
    for h in hits:
        m = rx.search(h["text"])
        if m:
            v = float(m.group(1))
            return v + (10 if kind == "target" else 1) if r.random() < err else v
    return None
