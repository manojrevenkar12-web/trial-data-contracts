"""One warehouse for one design: deliveries in, contracts checked, privacy applied, dbt models built, checks run.

The same class runs today's nightly ETL (every switch off) and the platform (every switch on); ablations turn one
switch off. Everything the pipeline notices is a Signal; the lab maps signals to incidents to time detection."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import duckdb
import pandas as pd

from ..ai.index import ProtocolIndex
from ..warehouse import runner
from ..world.trials import File, day_of, iso
from . import privacy
from .contracts import Violation, columns, validate, validate_batch

EXTRACT = {
    "TARGET_N": re.compile(r"Target enrolment:\s*(\d+)"),
    "LPI_DAY": re.compile(r"Last participant in by study day\s*(\d+)"),
    "MIN_AGE": re.compile(r"aged\s+(\d+)\s+to\s+\d+\s+years"),
}


@dataclass
class Signal:
    day: int
    feed: str
    country: str
    rule: str
    detail: str = ""


@dataclass
class Quarantined:
    file: File
    violations: list[Violation]


@dataclass
class LoadStats:
    files_loaded: int = 0
    files_quarantined: int = 0
    rows_loaded: int = 0
    rows_scanned: int = 0
    pii_spans_redacted: int = 0
    last_accepted: dict = field(default_factory=dict)   # (feed, country) -> last day a delivery was accepted


class Pipeline:
    def __init__(self, design: dict, contracts: dict, studies: dict, salt: str):
        self.d, self.C, self.studies, self.salt = design, contracts, studies, salt
        self.con = duckdb.connect()
        self.signals: list[Signal] = []
        self.quarantine: dict[str, Quarantined] = {}
        self.held_ids: list[str] = []
        self._keys: dict[str, str] = {}
        self._renames_seen: set[tuple[str, str]] = set()
        self.stats = LoadStats()
        self.extra_patterns: dict[str, dict[str, list[str]]] = {}
        self.index = ProtocolIndex(self.con)
        self.protocol: dict[str, dict] = {}       # study -> fields in force
        self.protocol_pending: dict[str, dict] = {}
        self._last_build_day = -1
        for feed, table in (("irt", "raw_irt"), ("edc", "raw_edc"), ("ctms", "raw_ctms")):
            cols = ", ".join(f'"{c}" varchar' for c in columns(contracts[feed]))
            self.con.execute(f"create table {table} ({cols}, _file varchar, _loaded_day integer)").fetchall()
        self.con.execute("create table protocol_in_force (STUDYID varchar, TARGET_N integer, LPI_DAY integer, "
                         "MIN_AGE integer, VERSION integer, SOURCE varchar)").fetchall()

    # ---------------------------------------------------------------- ingestion
    def ingest_many(self, files: list[File]) -> None:
        """A cycle's deliveries, in arrival order. Clean-ups and corrected resends act first, then each feed's files
        are checked against the contract together and the accepted ones loaded in one insert."""
        for f in files:
            if f.deletes or f.replaces:
                ids = f.deletes + f.replaces
                for t in ("raw_irt", "raw_edc"):
                    self.con.execute(f"delete from {t} where _file in (select unnest(?))", [ids]).fetchall()
                for i in ids:
                    self.quarantine.pop(i, None)
        for f in files:
            if f.feed == "protocol":
                self._protocol(f, f.day)
        for feed in ("ctms", "irt", "edc"):
            batch = [f for f in files if f.feed == feed and len(f.df.columns)]
            if not batch:
                continue
            accepted = batch
            if self.d["contracts"]:
                found = validate_batch([(f.id, f.df) for f in batch], self.C[feed], set(self.studies),
                                       self.extra_patterns.get(feed))
                accepted = []
                for f in batch:
                    v = found[f.id]
                    for x in v:
                        self.signals.append(Signal(f.day, feed, f.country, x.rule, x.column))
                    if v and self.d["quarantine"]:
                        self.quarantine[f.id] = Quarantined(f, v)
                        self.held_ids.append(f.id)
                        self.stats.files_quarantined += 1
                    else:
                        accepted.append(f)
            self._load(feed, accepted)

    def _load(self, feed: str, files: list[File]) -> None:
        if not files:
            return
        cols = columns(self.C[feed])
        frames = [f.df.reindex(columns=cols).assign(_file=f.id, _loaded_day=f.day) for f in files if len(f.df)]
        for f in files:   # freshness is the newest extract accepted, so a late file carrying old data does not count
            k = (feed, f.country)
            self.stats.last_accepted[k] = max(f.extract_day if f.extract_day is not None else f.day,
                                              self.stats.last_accepted.get(k, -1))
        self.stats.files_loaded += len(files)
        if not frames:
            return
        df = pd.concat(frames, ignore_index=True).astype(object)
        df = df.where(df.notna(), None)
        if self.d["pseudonymise"] and feed in ("irt", "edc"):
            df["SUBJID"] = [self._key(x) for x in df["SUBJID"]]
            if feed == "edc":
                df["BRTHDTC"] = [privacy.year_only(b) if b else b for b in df["BRTHDTC"]]
                red = [privacy.redact(c) if c else (c, 0) for c in df["COMMENT"]]
                df["COMMENT"] = [x[0] for x in red]
                hits = pd.Series([x[1] for x in red]).groupby(df["_file"]).sum()
                for fid, n in hits[hits > 0].items():
                    self.stats.pii_spans_redacted += int(n)
                    day, country = int(fid.split(":")[2].split("#")[0]), fid.split(":")[1]
                    self.signals.append(Signal(day, "edc", country, "pii", f"{n} spans"))
        table = {"irt": "raw_irt", "edc": "raw_edc", "ctms": "raw_ctms"}[feed]
        self.con.register("incoming", df)
        self.con.execute(f"insert into {table} select * from incoming").fetchall()
        self.con.unregister("incoming")
        self.stats.rows_loaded += len(df)

    def _key(self, subjid):
        if not subjid:
            return subjid
        k = self._keys.get(subjid)
        if k is None:
            k = self._keys[subjid] = privacy.subject_key(subjid, self.salt)
        return k

    def allow_pattern(self, feed: str, column: str, pattern: str, day: int) -> None:
        """A contract change (a new version adds a pattern), then a replay of the files it had held back."""
        self.extra_patterns.setdefault(feed, {}).setdefault(column, []).append(pattern)
        for fid, q in list(self.quarantine.items()):
            if q.file.feed == feed and all(v.rule == "pattern" and v.column == column for v in q.violations):
                if not validate(q.file.df, self.C[feed], set(self.studies), self.extra_patterns.get(feed)):
                    del self.quarantine[fid]
                    self._load(feed, [q.file])

    # ---------------------------------------------------------------- protocol documents
    def _protocol(self, f: File, day: int) -> None:
        r = f.df.iloc[0]
        study, version, eff = r["STUDYID"], int(r["VERSION"]), day_of(r["EFFECTIVE"])
        self.index.add(study, version, eff, r["TEXT"], versioned=self.d["doc_versions"])
        if not self.d["doc_versions"]:
            return
        fields = {"STUDYID": study, "VERSION": version}
        for k, rx in EXTRACT.items():
            m = rx.search(r["TEXT"])
            fields[k] = int(m.group(1)) if m else None
        if fields["MIN_AGE"] is None and study in self.protocol:
            fields["MIN_AGE"] = self.protocol[study]["MIN_AGE"]
        v = validate(pd.DataFrame([fields]), self.C["protocol"], set(self.studies))
        if v:
            self.signals.append(Signal(day, "protocol", study, "extract", "; ".join(map(str, v))))
            self.protocol_pending[study] = fields
            return  # keep_previous_version
        self.protocol[study] = {**fields, "SOURCE": f"protocol v{version}"}

    def curate(self, study: str, fields: dict, day: int) -> None:
        """A curator enters the fields of an amendment the extractor could not read."""
        self.protocol[study] = {**fields, "SOURCE": f"protocol v{fields['VERSION']} (curated)"}
        self.protocol_pending.pop(study, None)

    def planning_sheet(self, study: str, fields: dict) -> None:
        """Today: targets come from the planning sheet, updated by hand."""
        self.protocol[study] = {**fields, "SOURCE": "planning sheet"}

    # ---------------------------------------------------------------- build and checks
    def build(self, day: int, recent_window: int) -> None:
        self.con.execute("delete from protocol_in_force").fetchall()
        rows = [(p["STUDYID"], p["TARGET_N"], p["LPI_DAY"], p["MIN_AGE"], p["VERSION"], p["SOURCE"])
                for p in self.protocol.values()]
        if rows:
            self.con.executemany("insert into protocol_in_force values (?, ?, ?, ?, ?, ?)", rows).fetchall()
        vars_ = {"as_of": iso(day), "recent_window_days": recent_window, "dedup": self.d["dedup"],
                 "site_map": self.d["site_map"], "lenient_dates": not self.d["contracts"]}
        sizes = runner.build(self.con, vars_)
        self.stats.rows_scanned += self._scanned(day, sizes)
        self._last_build_day = day
        self._checks(day)

    def _scanned(self, day: int, sizes: dict) -> int:
        """Modelled warehouse work: a full refresh reads every raw row for every model that reads raw data;
        an incremental build reads only rows loaded since the last build, plus the small dimensions."""
        tables = ("raw_irt", "raw_edc", "raw_ctms")
        raw = {t: self.con.execute(f"select count(*) from {t}").fetchall()[0][0] for t in tables}
        new = {t: self.con.execute(f"select count(*) from {t} where _loaded_day > ?",
                                   [self._last_build_day]).fetchall()[0][0] for t in tables}
        readers = {"raw_irt": 3, "raw_edc": 2, "raw_ctms": 3}   # models that read each raw table, directly or not
        src = new if self.d["incremental"] else raw
        return sum(src[t] * readers[t] for t in raw) + sizes.get("dim_site", 0) + sizes.get("dim_study", 0)

    def _checks(self, day: int) -> None:
        """Observability checks that run after every build (the dbt tests in schema.yml, as data checks)."""
        if not self.d["contracts"]:
            return
        dup = self.con.execute(
            "select left(SITEID, 2), count(*) from (select STUDYID, SUBJID, any_value(SITEID) as SITEID, count(*) n "
            "from raw_irt group by 1, 2 having count(*) > 1) group by 1").fetchall()
        for c, n in dup:
            self.signals.append(Signal(day, "irt", c, "duplicate", f"{n} participants"))
        orphans = self.con.execute(
            "select left(r.site_code, 2), count(*) from stg_irt_randomisations r left join int_site_keys k "
            "on r.study_id = k.study_id and r.site_code = k.code where k.code is null group by 1").fetchall()
        for c, n in orphans:
            self.signals.append(Signal(day, "irt", c, "orphan", f"{n} randomisations without a site"))
        renamed = self.con.execute(
            "select distinct PREV_SITEID, SITEID from raw_ctms where PREV_SITEID <> ''").fetchall()
        fresh = {(a, b) for a, b in renamed} - self._renames_seen
        for c in sorted({a[:2] for a, _ in fresh}):
            self.signals.append(Signal(day, "ctms", c, "renamed", f"{sum(a[:2] == c for a, _ in fresh)} site codes"))
        self._renames_seen |= fresh

    def stale(self, day: int, sla: int, active_countries: set[str]) -> dict[str, int]:
        """Countries whose IRT feed has had no accepted delivery for longer than the SLA -> last accepted day."""
        out = {}
        for c in active_countries:
            last = self.stats.last_accepted.get(("irt", c))
            if last is None or day - last > sla:
                out[c] = last if last is not None else -1
        return out

    # ---------------------------------------------------------------- reads
    def q(self, sql: str, params=None) -> pd.DataFrame:
        return self.con.execute(sql, params or []).df()

