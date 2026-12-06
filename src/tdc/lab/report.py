"""Builds README.md and web/public/data/report.json from reports/. Never edit those two files by hand."""
from __future__ import annotations

import json
import re
import sys

import yaml

from ..paths import CONFIG, REPORTS, ROOT
from . import lock
from .contract import evaluate

WEB_DATA = ROOT / "web" / "public" / "data"

NAMES = {
    "nightly_etl": "Today: nightly ETL into a star schema",
    "llm_alone": "A model reading the raw files",
    "platform": "**The platform**",
    "platform_no_contracts": "Platform without data contracts",
    "platform_no_quarantine": "Platform that alerts but still loads broken files",
    "platform_no_dedup": "Platform without de-duplication",
    "platform_no_site_map": "Platform without the site-code map",
    "platform_no_freshness": "Platform without freshness checks and nowcast",
    "platform_no_pseudonymise": "Platform without pseudonymisation",
    "platform_no_doc_versions": "Platform reading targets from the planning sheet",
    "platform_full_refresh": "Platform rebuilding everything every run",
    "platform_no_grounding": "Platform without the narrative grounding check",
}
WHAT = {
    "nightly_etl": "Loads every file as it comes, rebuilds everything, joins facts to the latest site list, takes "
                   "targets from a planning sheet updated by hand; problems are found at the monthly reconciliation",
    "llm_alone": "A language model is handed the raw vendor files and protocol PDFs each week and asked for the "
                 "numbers, the alerts and the answers",
    "platform": "Contracts on every file, quarantine, de-duplication, a site-code map, freshness checks with a "
                "nowcast, pseudonymisation before load, versioned protocol extraction and retrieval, incremental "
                "dbt models, grounded narratives",
}
INCIDENTS = {
    "late_feed": "A country's randomisation feed goes quiet for weeks",
    "duplicate_resend": "A vendor re-sends two or three weeks of files",
    "date_format": "A vendor switches to day-first dates",
    "site_code_remap": "A country's sites are renamed in a system migration",
    "phi_free_text": "Site staff type names and birth dates into comments",
    "column_rename": "A vendor renames the randomisation-date column",
    "new_country": "A new country opens with a new site-code format",
    "protocol_amendment": "A protocol amendment changes the target",
}
KINDS = {"country_count": "Randomised in a country", "study_count": "Randomised in a study",
         "screen_fail": "Screen-failure rate", "target": "Current target enrolment", "min_age": "Minimum age",
         "stalled_count": "Stalled sites"}


def _load(name: str) -> dict | None:
    p = REPORTS / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def pct(v, d: int = 0, sign: bool = False) -> str:
    if v is None:
        return "–"
    s = f"{100 * abs(v):.{d}f}%"
    return ("+" if v >= 0 else "−") + s if sign else ("−" + s if v < 0 else s)


def num(v, d: int = 0, sign: bool = False) -> str:
    if v is None:
        return "–"
    s = f"{abs(v):,.{d}f}"
    return ("+" if v >= 0 else "−") + s if sign else ("−" + s if v < 0 else s)


def eur(v, d: int = 0, sign: bool = False) -> str:
    if v is None:
        return "–"
    s = f"€{abs(v):,.{d}f}"
    return ("+" if v >= 0 else "−") + s if sign else ("−" + s if v < 0 else s)


def days(v) -> str:
    return "–" if v is None else f"{v:.0f} d" if v >= 10 else f"{v:.1f} d"


def _table(head, rows, right=None) -> str:
    right = right if right is not None else set(range(1, len(head)))
    rule = "|" + "|".join("---:" if i in right else "---" for i in range(len(head))) + "|"
    return "\n".join(["| " + " | ".join(head) + " |", rule] + ["| " + " | ".join(r) + " |" for r in rows])


def m(r, d, k):
    return r["designs"][d][k]["mean"]


def designs_table(r: dict, names=("nightly_etl", "llm_alone", "platform")) -> str:
    rows = []
    for d in names:
        rows.append([NAMES[d], f"{num(m(r, d, 'wrong_alerts'), 1)}", num(m(r, d, "false_site_alerts"), 0),
                     pct(m(r, d, "count_error_pct"), 1), pct(m(r, d, "count_error_max_pct")),
                     num(m(r, d, "wrong_protocol_days")), pct(m(r, d, "answer_accuracy")),
                     f"{num(m(r, d, 'defects_detected'), 1)} of {num(m(r, d, 'defects'))}",
                     days(m(r, d, "days_to_detect")), num(m(r, d, "identifiers_exposed")),
                     num(m(r, d, "ungrounded_shown"), 1), num(m(r, d, "analyst_hours")), eur(m(r, d, "cost_eur"))])
    return _table(["Design", "Wrong study alerts", "False site alerts", "Count error (mean)",
                   "Count error (worst week)",
                   "Days on a superseded protocol", "Questions answered right", "Problems found",
                   "Days to find", "Patient identifiers reaching AI", "Invented numbers shown", "Analyst hours",
                   "Cost (modelled)"], rows)


def ablation_table(r: dict) -> str:
    p = r["paired"]
    rows = []
    for k in [k for k in r["designs"] if k.startswith("platform_")]:
        def g(x, k=k):
            return p[f"{k}.{x}"]["mean"]
        rows.append([NAMES[k].replace("Platform ", "").capitalize(), num(g("wrong_alerts"), 1, True),
                     num(g("false_site_alerts"), 0, True), pct(g("count_error_max_pct"), 0, True),
                     num(g("wrong_protocol_days"), 0, True), pct(g("answer_accuracy"), 1, True),
                     num(g("defects_undetected"), 1, True), num(g("identifiers_exposed"), 0, True),
                     num(g("ungrounded_shown"), 1, True), num(g("rows_scanned") / 1000, 0, True) + "k",
                     num(g("analyst_hours"), 0, True)])
    return _table(["Switch turned off", "Wrong study alerts", "False site alerts", "Worst count error",
                   "Days on old protocol", "Answers right", "Problems never found", "Identifiers reaching AI",
                   "Invented numbers shown", "Rows scanned", "Analyst hours"], rows)


def incidents_table(r: dict, split: str) -> str:
    w = yaml.safe_load((CONFIG / "world.yml").read_text(encoding="utf-8"))
    rows = []
    for inc in w["incidents"][split]:
        k = inc["kind"]
        if k in ("new_country", "protocol_amendment"):
            continue
        cells = [INCIDENTS[k] + f" ({inc.get('country', inc.get('study'))})"]
        for d in ("nightly_etl", "llm_alone", "platform"):
            seeds = r["per_seed"].values()
            vals = [s[d].get(f"detect_{k}") for s in seeds]
            found = [v for v in vals if v is not None]
            cells.append(f"{days(sum(found) / len(found))}" + (f", missed in {len(vals) - len(found)}"
                                                                 if len(found) < len(vals) else "")
                         if found else "never")
        rows.append(cells)
    return _table(["Incident", "Today", "Model alone", "Platform"], rows)


def answers_table(r: dict) -> str:
    rows = [[v, *(pct(m(r, d, f"answer_{k}")) for d in ("nightly_etl", "llm_alone", "platform"))]
            for k, v in KINDS.items()]
    return _table(["Question", "Today (analyst)", "Model alone", "Platform"], rows)


def claims_md(claims: list[dict]) -> str:
    def f(v):
        return "–" if v is None else (f"{v:.4g}" if isinstance(v, float) else str(v))
    return _table(["", "Claim", "Value", "Against"],
                  [["✅" if c["passed"] else "❌", c["claim"], f(c["value"]), f(c["against"])] for c in claims],
                  right={2, 3})


def dev_vs_heldout(dev: dict, held: dict) -> str:
    rows = []
    for k, lab, f in (("wrong_alerts", "Wrong study alerts", lambda v: num(v, 1)),
                      ("false_site_alerts", "False site alerts", lambda v: num(v, 0)),
                      ("count_error_max_pct", "Worst count error", pct),
                      ("wrong_protocol_days", "Days on a superseded protocol", lambda v: num(v, 0)),
                      ("answer_accuracy", "Questions answered right", pct),
                      ("defects_undetected", "Problems never found", lambda v: num(v, 1)),
                      ("days_to_detect", "Days to find a problem", days),
                      ("identifiers_exposed", "Patient identifiers reaching AI", lambda v: num(v, 0)),
                      ("good_files_quarantined", "Good files held back", lambda v: num(v, 0)),
                      ("cost_eur", "Cost per sample (modelled)", eur)):
        rows.append([lab, f(m(dev, "platform", k)), f(m(held, "platform", k)), f(m(held, "nightly_etl", k))])
    return _table(["", "Platform, development", "Platform, held-out", "Today, held-out"], rows)


def shocks_md(split: str) -> str:
    w = yaml.safe_load((CONFIG / "world.yml").read_text(encoding="utf-8"))
    out = []
    for i in sorted(w["incidents"][split], key=lambda x: x.get("start", x.get("day", 0))):
        k = i["kind"]
        where = i.get("country", i.get("study"))
        when = i.get("start", i.get("day"))
        extra = {"late_feed": f", files {i.get('delay')} days late for {i.get('days')} days",
                 "duplicate_resend": f", {i.get('lookback')} days of files sent again",
                 "column_rename": f", {i.get('column')} becomes {i.get('to')}",
                 "new_country": f", {i.get('sites_per_study')} sites per study with codes like BR-001",
                 "phi_free_text": ", written " + ("as site staff abbreviate" if i.get("style") == "shorthand"
                                                  else "in full"),
                 "protocol_amendment": f", target to {i.get('target')}, worded "
                                       + ("as the extractor expects" if i.get("phrasing") == "standard"
                                          else "as narrative prose"),
                 }.get(k, "")
        out.append(f"- day {when}: {INCIDENTS[k].lower()} ({where}){extra}")
    return "\n".join(out)


def build() -> dict:
    dev = _load("dev")
    if dev is None:
        raise SystemExit("run `tdc dev` first")
    held = _load("heldout")
    r = held or dev
    split = "heldout" if held else "dev"
    claims = evaluate(r, yaml.safe_load((CONFIG / "evals.yml").read_text(encoding="utf-8")))
    w = yaml.safe_load((CONFIG / "world.yml").read_text(encoding="utf-8"))
    p = r["paired"]
    v = {
        "primary_split": "five held-out samples with incidents never seen while building, run once" if held
        else "the five development samples",
        "seeds": ", ".join(map(str, r["seeds"])), "days": str(w["days"]), "studies": str(len(w["studies"])),
        "sites": num(sum(s["sites"] for s in w["studies"])), "countries": str(len(w["countries"])),
        "weeks": str(w["days"] // w["run_every_days"]),
        "designs_table": designs_table(r), "ablation_table": ablation_table(r),
        "incidents_table": incidents_table(r, split), "answers_table": answers_table(r),
        "claims": claims_md(claims), "claims_held": f"{sum(c['passed'] for c in claims)} of {len(claims)}",
        "dev_vs_heldout": dev_vs_heldout(dev, held) if held else "_Held-out not run yet._",
        "heldout_shocks": shocks_md("heldout"), "dev_shocks": shocks_md("dev"),
        **{f"{k}_{d}": f(m(r, d, key)) for d in ("nightly_etl", "llm_alone", "platform")
           for k, key, f in (("wrong", "wrong_alerts", lambda x: num(x, 1)),
                             ("site", "false_site_alerts", lambda x: num(x, 0)),
                             ("cerr", "count_error_pct", lambda x: pct(x, 1)),
                             ("cmax", "count_error_max_pct", pct),
                             ("proto", "wrong_protocol_days", lambda x: num(x, 0)),
                             ("ans", "answer_accuracy", pct),
                             ("found", "defects_detected", lambda x: num(x, 1)),
                             ("ttd", "days_to_detect", days),
                             ("ids", "identifiers_exposed", lambda x: num(x, 0)),
                             ("free", "free_text_exposed", lambda x: num(x, 0)),
                             ("invent", "ungrounded_shown", lambda x: num(x, 1)),
                             ("hours", "analyst_hours", lambda x: num(x, 0)),
                             ("cost", "cost_eur", eur),
                             ("llm", "llm_eur", lambda x: eur(x, 2)),
                             ("rows", "rows_scanned", lambda x: num(x / 1000, 0) + "k"),
                             ("goodq", "good_files_quarantined", lambda x: num(x, 0)),
                             ("missed_site", "missed_site_alerts", lambda x: num(x, 0)),
                             ("truth_weeks", "true_alert_weeks", lambda x: num(x, 0)))},
        "defects": num(m(r, "platform", "defects")),
        "rows_ratio": num(m(r, "platform_full_refresh", "rows_scanned") / m(r, "platform", "rows_scanned"), 0),
        "contracts_wrong": num(p["platform_no_contracts.wrong_alerts"]["mean"], 1, True),
        "contracts_site": num(p["platform_no_contracts.false_site_alerts"]["mean"], 0, True),
        "map_cmax": pct(m(dev, "platform_no_site_map", "count_error_max_pct")),
        "map_cmax_full": pct(m(dev, "platform", "count_error_max_pct")),
        "docs_days": num(m(r, "platform_no_doc_versions", "wrong_protocol_days")),
        "fresh_site": num(p["platform_no_freshness.false_site_alerts"]["mean"], 0, True),
        "fresh_missed": num(p["platform_no_freshness.missed_site_alerts"]["mean"] if
                            "platform_no_freshness.missed_site_alerts" in p else None, 0, True),
    }
    text = (ROOT / "docs" / "README.template.md").read_text(encoding="utf-8")
    missing = sorted(set(re.findall(r"\{\{(\w+)\}\}", text)) - set(v))
    if missing:
        raise SystemExit(f"README template uses unknown variables: {missing}")
    readme = re.sub(r"\{\{(\w+)\}\}", lambda mm: v[mm.group(1)], text)
    slim = {k: {kk: vv for kk, vv in x.items() if kk != "per_seed"} if x else None for k, x in
            (("dev", dev), ("heldout", held))}
    web = {"primary": "heldout" if held else "dev", **slim, "claims": claims,
           "names": {k: n.strip("*") for k, n in NAMES.items()}, "what": WHAT, "incidents": INCIDENTS,
           "kinds": KINDS, "detect": {s: _detect(x, s) for s, x in (("dev", dev), ("heldout", held)) if x}}
    return {"readme": readme, "web": web, "primary": web["primary"]}


def _detect(r: dict, split: str) -> list[dict]:
    w = yaml.safe_load((CONFIG / "world.yml").read_text(encoding="utf-8"))
    out = []
    for inc in w["incidents"][split]:
        k = inc["kind"]
        if k in ("new_country", "protocol_amendment"):
            continue
        row = {"kind": k, "label": INCIDENTS[k], "where": inc.get("country", ""),
               "start": inc.get("start", inc.get("day"))}
        for d in ("nightly_etl", "llm_alone", "platform"):
            vals = [s[d].get(f"detect_{k}") for s in r["per_seed"].values()]
            found = [v for v in vals if v is not None]
            row[d] = {"days": sum(found) / len(found) if found else None, "missed": len(vals) - len(found)}
        out.append(row)
    return out


def render() -> None:
    w = build()
    (ROOT / "README.md").write_text(w["readme"], encoding="utf-8")
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    (WEB_DATA / "report.json").write_text(json.dumps(w["web"], indent=1, default=float) + "\n", encoding="utf-8")
    print(f"README.md and web/public/data/report.json from {w['primary']} results", file=sys.stderr)


def check() -> int:
    held = _load("heldout")
    claims = evaluate(held or _load("dev"), yaml.safe_load((CONFIG / "evals.yml").read_text(encoding="utf-8")))
    for c in claims:
        print(f"{'PASS' if c['passed'] else 'FAIL'}  {c['id']}: {c['value']} vs {c['against']}")
    print(f"{sum(c['passed'] for c in claims)} of {len(claims)} claims hold on {'held-out' if held else 'dev'}")
    problems = lock.check()
    for q in problems:
        print(f"LOCK  {q}")
    return 1 if problems else 0
