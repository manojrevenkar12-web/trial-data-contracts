"""Runs one design over one sample: 30 weekly cycles of deliveries, loads, builds, checks, alerts and questions.

Every design sees the same participants, the same files and the same incidents. What differs is what each design
notices, how fast the problem is fixed once noticed, and what reaches the agent."""
from __future__ import annotations

import os

import pandas as pd

from ..ai import ask
from ..ai.raw_reader import RawReader
from ..ai.warning import Estimates, from_pipeline, grounded, invent, narrative
from ..config import contracts
from ..ingest import privacy
from ..ingest.pipeline import Pipeline, Signal
from ..world.trials import Fixes, Incident, Trials, rng_for

FIXABLE = {"date_format", "column_rename", "duplicate_resend", "phi_free_text", "new_country", "protocol_amendment",
           "site_code_remap"}
RULE_TO_KIND = {"freshness": "late_feed", "date_format": "date_format", "missing_column": "column_rename",
                "duplicate": "duplicate_resend", "orphan": "site_code_remap", "renamed": "site_code_remap",
                "pii": "phi_free_text",
                "extract": "protocol_amendment"}


def _match(sig, inc: Incident) -> bool:
    k = RULE_TO_KIND.get(sig.rule)
    if sig.rule == "pattern" and sig.detail == "SITEID":
        k = "new_country"
    if k != inc.kind or sig.day < inc.start:
        return False
    if k == "protocol_amendment":
        return inc.p["study"] == sig.country and inc.p["phrasing"] != "standard"
    return inc.p.get("country") == sig.country


def run(T: Trials, design: dict, A: dict, L: dict, name: str, keep: dict | None = None) -> dict:
    W, ops, M = T.W, A["ops"], A["model"]
    rw, days = W["recent_window_days"], T.days
    design = dict(design)
    mode = design["mode"]
    salt = os.environ.get("TDC_PII_SALT", "lab-salt-not-a-secret")
    fx = Fixes()
    pipe = Pipeline(design, contracts(), T.studies, salt) if mode != "llm_raw" else None
    reader = RawReader(T.seed, M) if mode == "llm_raw" else None
    run_days = list(range(W["run_every_days"], days + 1, W["run_every_days"]))
    questions = ask.make(T, L["questions_per_sample"], run_days)
    by_day: dict[int, list] = {}
    for q in questions:
        by_day.setdefault(q.day, []).append(q)
    versioned = design.get("doc_versions", True) and mode != "etl"
    planned = {sid: {"target": s["target"], "lpi_day": s["lpi_day"]} for sid, s in T.studies.items()}
    applied: set[str] = set()
    m = dict.fromkeys(("false_alerts", "missed_alerts", "alert_weeks", "true_alert_weeks", "false_site_alerts",
                       "missed_site_alerts", "site_alert_truth", "count_err_sum", "count_err_n", "count_err_max",
                       "wrong_protocol_days", "questions", "answered_right", "narratives", "ungrounded_shown",
                       "narratives_blocked", "analyst_hours", "llm_tokens", "recon_runs", "protocol_updates",
                       "late_flags"), 0.0)
    per_kind: dict[str, list[int]] = {k: [0, 0] for k in ask.KINDS}
    seen_signals = 0
    prev = 0
    for d in run_days:
        r = rng_for(T.seed, name, d)
        # fixes that fall due before this cycle's deliveries
        for i in T.incidents:
            f = fx.fixed.get(i.id)
            if f is None or f > d or i.id in applied:
                continue
            applied.add(i.id)
            if pipe is not None and i.kind == "new_country":
                pipe.allow_pattern("irt", "SITEID", r"^[A-Z]{2}-[0-9]{3}$", f)
                pipe.allow_pattern("edc", "SITEID", r"^[A-Z]{2}-[0-9]{3}$", f)
                pipe.allow_pattern("ctms", "SITEID", r"^[A-Z]{2}-[0-9]{3}$", f)
            if pipe is not None and i.kind == "protocol_amendment" and versioned:
                v = T.protocol_at(i.p["study"], f)
                pipe.curate(i.p["study"], {"STUDYID": v["study"], "VERSION": v["version"], "TARGET_N": v["target"],
                                           "LPI_DAY": v["lpi_day"], "MIN_AGE": v["min_age"]}, f)
                m["analyst_hours"] += ops["analyst_hours"]["protocol_update"]
            if pipe is not None and i.kind == "site_code_remap":
                design["site_map"] = True
                pipe.d["site_map"] = True
        # deliveries
        files = T.deliveries(prev, d, fx)
        if pipe is not None:
            pipe.ingest_many(files)
        else:
            for f in files:
                reader.ingest(f, f.day)
        # today's planning sheet: amendments reach it by hand, weeks later
        if not versioned:
            for sid in T.studies:
                v = T.protocol_at(sid, max(0, d - ops["manual_protocol_lag_days"]))
                if planned[sid]["target"] != v["target"] or planned[sid]["lpi_day"] != v["lpi_day"]:
                    m["protocol_updates"] += 1
                    m["analyst_hours"] += ops["analyst_hours"]["protocol_update"]
                planned[sid] = {"target": v["target"], "lpi_day": v["lpi_day"]}
                if pipe is not None:
                    pipe.planning_sheet(sid, {"STUDYID": sid, "VERSION": v["version"], "TARGET_N": v["target"],
                                              "LPI_DAY": v["lpi_day"], "MIN_AGE": T.studies[sid]["min_age"]})
        # build, check, estimate
        if pipe is not None:
            pipe.build(d, rw)
            known = pipe.q("select distinct country from dim_site where status = 'ACTIVE'")["country"].tolist()
            stale = pipe.stale(d, ops["freshness_sla_days"], set(known)) if design["freshness"] else {}
            for c in stale:
                pipe.signals.append(Signal(d, "irt", c, "freshness"))
            est = from_pipeline(pipe, d, design, A, rw, stale)
            sf = dict(pipe.q("select study_id, screen_fail_rate from mart_screening").itertuples(index=False))
            m["late_flags"] += len(stale)
            # detection from what the pipeline noticed (contracts, checks, freshness, privacy scan)
            new = pipe.signals[seen_signals:]
            seen_signals = len(pipe.signals)
            for sig in new:
                for i in T.incidents:
                    if i.id not in fx.detected and _match(sig, i):
                        fx.detected[i.id] = sig.day
                        if i.kind in FIXABLE:
                            fx.fixed[i.id] = max(sig.day, d) + ops["fix_lag_days"]
                        m["analyst_hours"] += ops["analyst_hours"]["incident_triage"]
        else:
            est = reader.estimates(d, A, rw, T.studies, planned)
            sf = {sid: reader.screen_fail(sid, d, r) for sid in T.studies}
        truth = T.truth(d, A)
        # alerts
        if d >= A["alerts"]["start_day"]:
            for sid, t in truth["studies"].items():
                e = est.studies[sid]
                m["true_alert_weeks"] += t["at_risk"]
                m["alert_weeks"] += e["at_risk"]
                if e["at_risk"] and not t["at_risk"]:
                    m["false_alerts"] += 1
                    m["analyst_hours"] += ops["analyst_hours"]["false_alert"]
                    if mode != "platform" and r.random() < ops["investigation_catch"]:
                        _detect_any(T, fx, d, ops, r)
                if t["at_risk"] and not e["at_risk"]:
                    m["missed_alerts"] += 1
                if e["at_risk"]:
                    text, payload = narrative(sid, e, d, rw, r)
                    if r.random() < M["narrative_invention"]:
                        text = invent(text, r)
                    m["narratives"] += 1
                    m["llm_tokens"] += M["tokens_per_narrative"]
                    if not grounded(text, payload):
                        if design.get("grounding"):
                            m["narratives_blocked"] += 1
                        else:
                            m["ungrounded_shown"] += 1
            pred = {T.site_lookup.get(k) for k in est.stalled} - {None}
            m["false_site_alerts"] += len(pred - truth["stalled"])
            m["missed_site_alerts"] += len(truth["stalled"] - pred)
            m["site_alert_truth"] += len(truth["stalled"])
        for sid, t in truth["studies"].items():
            e = est.studies[sid]
            if t["randomised"] >= 20:
                err = abs(e["randomised"] - t["randomised"]) / t["randomised"]
                m["count_err_sum"] += err
                m["count_err_n"] += 1
                m["count_err_max"] = max(m["count_err_max"], err)
            if e["target"] != t["target"]:
                m["wrong_protocol_days"] += W["run_every_days"]
        # questions
        for q in by_day.get(d, []):
            want = ask.truth_answer(q, truth, T)
            got = _answer(q, est, sf, pipe, reader, design, mode, A, M, d, r, versioned)
            if mode == "etl":
                m["analyst_hours"] += ops["analyst_hours"]["question"]
            elif mode == "platform":
                m["llm_tokens"] += M["tokens_per_governed_question"]
            ok = ask.correct(q, got, want)
            m["questions"] += 1
            m["answered_right"] += ok
            per_kind[q.kind][0] += ok
            per_kind[q.kind][1] += 1
        # today's monthly reconciliation finds some open problems by hand
        if mode != "platform" and d % ops["reconciliation_every_days"] == 0:
            m["recon_runs"] += 1
            m["analyst_hours"] += ops["analyst_hours"]["reconciliation_per_study"] * len(T.studies)
            for i in T.incidents:
                if i.defect and i.id not in fx.detected and fx.active(i, d) \
                        and r.random() < ops["reconciliation_catch"]:
                    _mark(i, fx, d, ops)
        prev = d
    if keep is not None:
        keep.update(pipe=pipe, reader=reader, fixes=fx)
    return _finish(T, m, per_kind, fx, pipe, reader, design, mode, A)


def _mark(i: Incident, fx: Fixes, d: int, ops: dict) -> None:
    fx.detected[i.id] = d
    if i.kind in FIXABLE:
        fx.fixed[i.id] = d + ops["fix_lag_days"]


def _detect_any(T: Trials, fx: Fixes, d: int, ops: dict, r) -> None:
    open_ = [i for i in T.incidents if i.defect and i.id not in fx.detected and fx.active(i, d)]
    if open_:
        _mark(open_[int(r.integers(0, len(open_)))], fx, d, ops)


def _answer(q, est: Estimates, sf, pipe, reader, design, mode, A, M, d, r, versioned):
    if q.kind in ("target", "min_age"):
        if mode == "llm_raw":
            if q.kind == "min_age":
                return reader.min_age(q.study, d)
            return float(reader.protocol(q.study, d, {"target": est.studies[q.study]["target"],
                                                       "lpi_day": est.studies[q.study]["lpi_day"]}, r)[0])
        if mode == "etl":
            row = pipe.q("select target_n, min_age from dim_study where study_id = ?", [q.study])
            return float(row.iloc[0]["target_n" if q.kind == "target" else "min_age"])
        hits = pipe.index.search(q.study, q.text, d, versioned=versioned)
        return ask.read_passage(hits, q.kind, r, M["chunk_read_error"])
    if mode == "platform" and r.random() < M["intent_error"]:
        return ask.wrong_slot(q, est, sf, r)
    return ask.from_estimates(q, est, sf)


def _finish(T, m, per_kind, fx, pipe, reader, design, mode, A) -> dict:
    ops, M = A["ops"], A["model"]
    defects = [i for i in T.incidents if i.defect]
    det = [fx.detected[i.id] - i.start for i in defects if i.id in fx.detected]
    if pipe is not None:
        ai = pipe.q("select subject_id, birth, comment from mart_subject_ai")
        dob = int(ai.loc[ai["birth"].astype(str).str.len() >= 10, "subject_id"].nunique())
        ids = [i for ids in T.phi_truth.values() for i in ids]
        comments = ai["comment"].fillna("").astype(str)
        free = int(sum(privacy.leaked(c, ids) for c in comments if c))
        q = pipe.stats
        files_q, rows_scanned = q.files_quarantined, q.rows_scanned
        corrupt = {fid for bag in fx.corrupted.values() for fid in bag}
        good_q = sum(1 for fid in pipe.held_ids if fid not in corrupt)
        signals = len(pipe.signals)
        held_countries = {fid.split(":")[1] for fid in pipe.held_ids}
        noise = sum(1 for s in pipe.signals if not any(_match(s, i) for i in T.incidents)
                    and not (s.rule == "freshness" and s.country in held_countries))
    else:
        ex = reader.exposure(T.phi_truth)
        dob, free = ex["dob_exposed"], ex["free_text_exposed"]
        files_q = rows_scanned = good_q = signals = noise = 0
        m["llm_tokens"] += reader.tokens
    llm_eur = m["llm_tokens"] / 1e6 * M["eur_per_million_tokens"]
    wh_eur = rows_scanned / 1e6 * ops["eur_per_million_rows_scanned"]
    hours = m["analyst_hours"]
    cost = hours * ops["eur_per_analyst_hour"] + llm_eur + wh_eur
    n_alerts = m["alert_weeks"]
    return {
        "false_alerts": m["false_alerts"], "missed_alerts": m["missed_alerts"],
        "wrong_alerts": m["false_alerts"] + m["missed_alerts"], "alerts_raised": n_alerts,
        "true_alert_weeks": m["true_alert_weeks"],
        "alert_precision": (n_alerts - m["false_alerts"]) / n_alerts if n_alerts else None,
        "alert_recall": (m["true_alert_weeks"] - m["missed_alerts"]) / m["true_alert_weeks"]
        if m["true_alert_weeks"] else None,
        "false_site_alerts": m["false_site_alerts"], "missed_site_alerts": m["missed_site_alerts"],
        "count_error_pct": m["count_err_sum"] / m["count_err_n"] if m["count_err_n"] else None,
        "count_error_max_pct": m["count_err_max"], "wrong_protocol_days": m["wrong_protocol_days"],
        "answer_accuracy": m["answered_right"] / m["questions"] if m["questions"] else None,
        **{f"answer_{k}": (v[0] / v[1] if v[1] else None) for k, v in per_kind.items()},
        "defects": len(defects), "defects_detected": len(det),
        "defects_undetected": len(defects) - len(det),
        "days_to_detect": sum(det) / len(det) if det else None,
        "days_to_detect_max": max(det) if det else None,
        "dob_exposed": dob, "free_text_exposed": free, "identifiers_exposed": dob + free,
        "files_quarantined": files_q, "good_files_quarantined": good_q, "signals": signals,
        "signals_without_incident": noise, "late_flags": m["late_flags"],
        "narratives": m["narratives"], "ungrounded_shown": m["ungrounded_shown"],
        "narratives_blocked": m["narratives_blocked"],
        "rows_scanned": rows_scanned, "warehouse_eur": wh_eur, "llm_eur": llm_eur, "analyst_hours": hours,
        "cost_eur": cost,
        **{f"detect_{i.kind}": (fx.detected[i.id] - i.start if i.id in fx.detected else None) for i in T.incidents
           if i.defect},
    }


def to_frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)
