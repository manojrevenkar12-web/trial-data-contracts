"""The "model alone" design: a language model is given the raw vendor files and the protocol documents every week and
asked for the same numbers and alerts. Its reading is simulated from configs/agent.yml (model section): it sometimes
misses duplicates, misreads day-first dates, loses a renamed column, picks an older protocol version, and every count
it makes carries some error. It sees every identifier in the files, and it re-reads everything each week."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from ..world.trials import File, at_risk, day_of, rng_for
from .warning import Estimates

TARGET = re.compile(r"(?:Target enrolment:|approximately)\s*(\d+)")
LPI = re.compile(r"Last participant in by study day\s*(\d+)")
EXTEND = re.compile(r"extended by (\d+) weeks")
AGE = re.compile(r"aged\s+(\d+)\s+to")


class RawReader:
    def __init__(self, seed: int, M: dict):
        self.seed, self.M = seed, M
        self.files: dict[str, File] = {}
        self.docs: list[dict] = []
        self.tokens = 0

    def ingest(self, f: File, day: int) -> None:
        for i in f.deletes + f.replaces:
            self.files.pop(i, None)
        if f.feed == "protocol":
            r = f.df.iloc[0]
            self.docs.append({"study": r["STUDYID"], "version": int(r["VERSION"]), "day": day_of(r["EFFECTIVE"]),
                              "text": r["TEXT"]})
            return
        if not f.df.empty:
            self.files[f.id] = f

    # ---------------------------------------------------------------- reading
    def _irt(self, day: int, r) -> pd.DataFrame:
        frames = []
        for f in self.files.values():
            if f.feed != "irt":
                continue
            df = f.df
            if "RANDDT" not in df.columns:
                alt = [c for c in df.columns if c not in ("STUDYID", "SITEID", "SUBJID", "ARM")]
                if not alt or r.random() > self.M["raw_renamed_column"]:
                    continue
                df = df.rename(columns={alt[0]: "RANDDT"})
            d = df["RANDDT"].astype(str)
            if d.str.contains("/").any():
                dayfirst = r.random() < self.M["raw_dayfirst_read"]
                parsed = pd.to_datetime(d, format="%d/%m/%Y" if dayfirst else "%m/%d/%Y", errors="coerce")
            else:
                parsed = pd.to_datetime(d, format="%Y-%m-%d", errors="coerce")
            frames.append(pd.DataFrame({"study": df["STUDYID"], "site": df["SITEID"], "subj": df["SUBJID"],
                                        "day": (parsed - pd.Timestamp("2026-01-05")).dt.days}))
        if not frames:
            return pd.DataFrame(columns=["study", "site", "subj", "day", "country"])
        x = pd.concat(frames, ignore_index=True).dropna(subset=["day"])
        x = x[x["day"] <= day]
        if r.random() < self.M["raw_dedup_notice"]:
            x = x.drop_duplicates(["study", "subj"])
        x["country"] = x["site"].str[:2]
        return x

    def estimates(self, day: int, A: dict, rw: int, studies: dict, planned: dict) -> Estimates:
        r = rng_for(self.seed, "model-alone", day)
        x = self._irt(day, r)
        rows = sum(len(f.df) for f in self.files.values()) + sum(len(d["text"]) // 40 for d in self.docs)
        self.tokens += rows * self.M["tokens_per_raw_row"]
        out: dict[str, dict] = {}
        for sid in studies:
            g = x[x["study"] == sid]
            by = {c: float(len(h)) * max(0.0, r.normal(1, self.M["raw_count_noise"]))
                  for c, h in g.groupby("country")}
            recent = float(((g["day"] > day - rw)).sum()) * max(0.0, r.normal(1, self.M["raw_count_noise"]))
            tgt, lpi = self.protocol(sid, day, planned[sid], r)
            n = sum(by.values())
            out[sid] = {"randomised": n, "recent": recent, "target": tgt, "lpi_day": lpi, "by_country": by,
                        "at_risk": at_risk(n, recent / rw, tgt, lpi, day, A)}
        stalled = set()
        ctms = pd.concat([f.df for f in self.files.values() if f.feed == "ctms"] or [pd.DataFrame()],
                         ignore_index=True)
        if not ctms.empty and r.random() < self.M["raw_rename_follow"]:
            ren = ctms[ctms["PREV_SITEID"] != ""].drop_duplicates(["STUDYID", "PREV_SITEID"])
            to_new = {(a, b): c for a, b, c in zip(ren["STUDYID"], ren["PREV_SITEID"], ren["SITEID"], strict=True)}
            x["site"] = [to_new.get((a, b), b) for a, b in zip(x["study"], x["site"], strict=True)]
            gone = set(to_new)
            ctms = ctms[[(a, b) not in gone for a, b in zip(ctms["STUDYID"], ctms["SITEID"], strict=True)]]
        if not ctms.empty:
            act = ctms[ctms["SITESTAT"] == "ACTIVE"].drop_duplicates(["STUDYID", "SITEID"])
            last = x.groupby(["study", "site"])["day"].max().to_dict()
            for s in act.itertuples():
                a = day_of(s.ACTDT)
                if a > day - A["alerts"]["site_min_active_days"]:
                    continue
                if last.get((s.STUDYID, s.SITEID), -10 ** 6) <= day - A["alerts"]["site_stall_days"]:
                    stalled.add((s.STUDYID, s.SITEID))
        return Estimates(out, stalled)

    def protocol(self, study: str, day: int, planned: dict, r) -> tuple[int, int]:
        docs = sorted([d for d in self.docs if d["study"] == study and d["day"] <= day], key=lambda d: d["version"])
        if not docs:
            return planned["target"], planned["lpi_day"]
        pick = docs[-1] if r.random() < self.M["raw_latest_protocol"] or len(docs) == 1 else docs[-2]
        tgt, lpi = planned["target"], planned["lpi_day"]
        for d in docs[: docs.index(pick) + 1]:   # it reads the documents it chose in order
            m = TARGET.search(d["text"])
            tgt = int(m.group(1)) if m else tgt
            m = LPI.search(d["text"])
            if m:
                lpi = int(m.group(1))
            elif EXTEND.search(d["text"]):
                lpi = lpi + 7 * int(EXTEND.search(d["text"]).group(1))
        return tgt, lpi

    def min_age(self, study: str, day: int) -> int | None:
        docs = [d for d in self.docs if d["study"] == study and d["day"] <= day]
        m = AGE.search(docs[-1]["text"]) if docs else None
        return int(m.group(1)) if m else None

    def screen_fail(self, study: str, day: int, r) -> float | None:
        e = [f.df for f in self.files.values() if f.feed == "edc"]
        if not e:
            return None
        e = pd.concat(e, ignore_index=True)
        e = e[e["STUDYID"] == study]
        sf, rnd = (e["DSDECOD"] == "SCREEN FAILURE").sum(), (e["DSDECOD"] == "RANDOMIZED").sum()
        return float(sf / (sf + rnd)) * max(0.0, r.normal(1, self.M["raw_count_noise"])) if sf + rnd else None

    def exposure(self, phi_truth: dict) -> dict:
        """Everything in the files reaches the model."""
        e = [f.df for f in self.files.values() if f.feed == "edc"]
        if not e:
            return {"dob_exposed": 0, "free_text_exposed": 0}
        e = pd.concat(e, ignore_index=True)
        leaked = sum(1 for k, ids in phi_truth.items()
                     if any(any(i.lower() in str(c).lower() for i in ids) for c in
                            e.loc[(e["SUBJID"] == k[0]) & (e["DSDECOD"] == k[1]), "COMMENT"]))
        return {"dob_exposed": int(e["SUBJID"].nunique()), "free_text_exposed": int(leaked)}


def noisy(v: float, r: np.random.Generator, sd: float) -> float:
    return v * max(0.0, r.normal(1, sd))
