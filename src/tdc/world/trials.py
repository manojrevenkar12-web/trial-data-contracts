"""The simulated trial network: studies, sites, participants, the feeds vendors send, and the incidents those feeds
suffer. The generator keeps the truth (who was really randomised, when, under which protocol version), which is how
every design is scored. Same seed, same participants, same incidents for every design."""
from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

BASE_DATE = date(2026, 1, 5)
CC3 = {"FR": "FRA", "DE": "DEU", "ES": "ESP", "PL": "POL", "US": "USA", "JP": "JPN", "BR": "BRA"}
FIRST = ["Marie", "Lukas", "Sofia", "Jan", "Emma", "Pierre", "Anna", "Mateo", "Yuki", "Olivia", "Piotr", "Lucia",
         "Hugo", "Clara", "Kenji", "Noah", "Ines", "Marta", "Felix", "Chloe"]
LAST = ["Martin", "Schmidt", "Garcia", "Nowak", "Smith", "Tanaka", "Bernard", "Muller", "Lopez", "Kowalski",
        "Johnson", "Sato", "Dubois", "Fischer", "Fernandez", "Wojcik", "Brown", "Suzuki", "Moreau", "Weber"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
BENIGN = ["Visit window extended per investigator", "Rescreen approved by medical monitor", "Lab sample re-drawn",
          "Consent re-signed after amendment", "Prefers morning visits", "Transport arranged by site",
          "Spirometry repeated", "Diary training completed"]
DATE_COLS = {"irt": ["RANDDT"], "edc": ["RFICDTC", "DSSTDTC", "BRTHDTC"]}


def rng_for(*keys) -> np.random.Generator:
    return np.random.default_rng(zlib.crc32("|".join(map(str, keys)).encode()))


def iso(day: int) -> str:
    return (BASE_DATE + timedelta(days=int(day))).isoformat()


def day_of(s: str) -> int:
    return (date.fromisoformat(s) - BASE_DATE).days


@dataclass(frozen=True)
class Incident:
    id: str
    kind: str
    p: dict = field(hash=False, compare=False)

    @property
    def defect(self) -> bool:
        """Defects are things that went wrong; new countries and amendments are legitimate changes."""
        return self.kind not in ("new_country", "protocol_amendment")

    @property
    def start(self) -> int:
        return self.p.get("start", self.p.get("day", 0))


@dataclass
class Fixes:
    """One design's view of the incidents: when each was detected and fixed, and which files it corrupted."""
    detected: dict[str, int] = field(default_factory=dict)
    fixed: dict[str, int] = field(default_factory=dict)
    corrupted: dict[str, dict] = field(default_factory=dict)  # incident id -> {file id: clean frame or None}

    def active(self, i: Incident, day: int) -> bool:
        if i.kind == "late_feed":
            return i.p["start"] <= day < i.p["start"] + i.p["days"]
        return i.start <= day < self.fixed.get(i.id, 10 ** 9)


@dataclass
class File:
    id: str
    feed: str
    country: str
    day: int
    df: pd.DataFrame
    extract_day: int | None = None                      # the business day the vendor extracted it (late files carry
                                                        # an old one); None means the arrival day
    replaces: list[str] = field(default_factory=list)   # file ids whose rows this corrected resend supersedes
    deletes: list[str] = field(default_factory=list)    # file ids to remove (a duplicate resend, once found)


class Trials:
    def __init__(self, W: dict, split: str, seed: int):
        self.W, self.split, self.seed = W, split, seed
        self.days = W["days"]
        self.studies = {s["id"]: s for s in W["studies"]}
        self.incidents = [Incident(f"{split}-{i}-{d['kind']}", d["kind"], dict(d))
                          for i, d in enumerate(W["incidents"][split])]
        self.phi_truth: dict[tuple[str, str], list[str]] = {}
        self._sites()
        self._participants()
        self._feeds()
        self._protocols()
        self._index()

    # ---------------------------------------------------------------- generation
    def _sites(self) -> None:
        W, S = self.W, self.W["sites"]
        rows = []
        new = [i for i in self.incidents if i.kind == "new_country"]
        for s in W["studies"]:
            r = rng_for(self.seed, "sites", s["id"])
            weights = r.dirichlet(np.ones(len(W["countries"])) * 4)
            countries = r.choice(W["countries"], size=s["sites"], p=weights)
            counters: dict[str, int] = {}
            for c in countries:
                counters[c] = counters.get(c, 0) + 1
                rows.append({"study": s["id"], "country": c, "num": counters[c],
                             "code": f"{c}{counters[c]:03d}", "act": int(r.uniform(0, S["activation_spread_days"])),
                             "new_country": False})
            for inc in new:
                for k in range(inc.p["sites_per_study"]):
                    c = inc.p["country"]
                    rows.append({"study": s["id"], "country": c, "num": k + 1, "code": f"{c}-{k + 1:03d}",
                                 "act": int(inc.p["day"] + r.uniform(0, 14)), "new_country": True})
        sites = pd.DataFrame(rows)
        sites["site_key"] = sites["study"] + ":" + sites["code"]
        r = rng_for(self.seed, "speeds")
        sites["speed"] = r.lognormal(0, S["speed_sigma"], len(sites))
        sites["sf"] = r.uniform(*S["screen_fail"], len(sites))
        stall = r.random(len(sites)) < S["slowdown"]["share_sites"]
        sites["stall_day"] = np.where(stall, r.integers(*S["slowdown"]["from_day"], len(sites)), 10 ** 6)
        study_speed = {s: float(rng_for(self.seed, "study_speed", s).lognormal(0, S["study_speed_sigma"]))
                       for s in self.studies}
        sites["study_speed"] = sites["study"].map(study_speed)
        remap = {i.p["country"]: i.p["day"] for i in self.incidents if i.kind == "site_code_remap"}
        sites["remap_day"] = sites["country"].map(remap).fillna(10 ** 6).astype(int)
        sites["new_code"] = [f"{CC3[c]}{n:03d}" for c, n in zip(sites["country"], sites["num"], strict=True)]
        # calibrate each study so that a study speed of 1 reaches its target exactly on its planned LPI day
        mean_screen = float(np.mean(S["screen_days"]))
        for sid, s in self.studies.items():
            m = (sites["study"] == sid) & ~sites["new_country"]
            g = sites[m]
            capacity = float((g["speed"] * (1 - g["sf"]) * (s["lpi_day"] - g["act"] - mean_screen).clip(lower=0)).sum())
            sites.loc[sites["study"] == sid, "base"] = s["target"] / capacity
        self.sites = sites.reset_index(drop=True)
        self.study_speed = study_speed
        self.site_lookup = {(s, c): k for col in ("code", "new_code")
                            for s, c, k in zip(sites["study"], sites[col], sites["site_key"], strict=True)}

    def _participants(self) -> None:
        S, st = self.W["sites"], self.sites
        r = rng_for(self.seed, "participants")
        days = np.arange(self.days + 1)
        rate = (st["base"] * st["speed"] * st["study_speed"]).to_numpy()[:, None] * np.ones_like(days)[None, :]
        rate = np.where(days[None, :] >= st["act"].to_numpy()[:, None], rate, 0.0)
        rate = np.where(days[None, :] >= st["stall_day"].to_numpy()[:, None], rate * S["slowdown"]["factor"], rate)
        counts = r.poisson(rate)
        si, di = np.nonzero(counts)
        reps = counts[si, di]
        site_idx, consent = np.repeat(si, reps), np.repeat(di, reps)
        n = len(site_idx)
        sp = st.iloc[site_idx].reset_index(drop=True)
        screen = r.integers(S["screen_days"][0], S["screen_days"][1] + 1, n)
        decided = consent + screen
        randomised = r.random(n) >= sp["sf"].to_numpy()
        ages = np.array([r.integers(self.studies[s]["min_age"], self.studies[s]["max_age"] + 1) for s in sp["study"]])
        birth = [BASE_DATE - timedelta(days=int(a * 365.25 + r.integers(0, 365))) for a in ages]
        p = pd.DataFrame({"study": sp["study"], "site_key": sp["site_key"], "country": sp["country"],
                          "consent": consent, "decided": decided, "randomised": randomised,
                          "rand_day": np.where(randomised, decided, -1), "birth": [b.isoformat() for b in birth],
                          "sex": r.choice(["F", "M"], n), "arm": r.choice(["A", "B"], n),
                          "first": r.choice(FIRST, n), "last": r.choice(LAST, n)})
        p = p.sort_values(["study", "consent", "site_key"], kind="stable").reset_index(drop=True)
        p["subjid"] = p["study"] + "-" + (p.groupby("study").cumcount() + 1).map("{:05d}".format)
        self.participants = p

    def _feeds(self) -> None:
        F, p, st = self.W["feeds"], self.participants, self.sites.set_index("site_key")
        r = rng_for(self.seed, "feeds")
        rd = p[p["randomised"] & (p["rand_day"] <= self.days)]
        irt = pd.DataFrame({"STUDYID": rd["study"], "SUBJID": rd["subjid"], "RANDDT": rd["rand_day"].map(iso),
                            "ARM": rd["arm"], "_site": rd["site_key"], "_country": rd["country"],
                            "_event": rd["rand_day"]})
        irt["_deliver"] = irt["_event"] + r.integers(F["irt_lag_days"][0], F["irt_lag_days"][1] + 1, len(irt))
        self.irt = irt.reset_index(drop=True)
        site_lag = {k: int(r.integers(F["edc_lag_days"][0], F["edc_lag_days"][1] + 1)) for k in st.index}
        recs = []
        for status, col, mask in (("SCREENING", "consent", p["consent"] <= self.days),
                                  ("RANDOMIZED", "decided", p["randomised"] & (p["decided"] <= self.days)),
                                  ("SCREEN FAILURE", "decided", ~p["randomised"] & (p["decided"] <= self.days))):
            g = p[mask]
            recs.append(pd.DataFrame({"STUDYID": g["study"], "SUBJID": g["subjid"], "RFICDTC": g["consent"].map(iso),
                                      "DSDECOD": status, "DSSTDTC": g[col].map(iso), "BRTHDTC": g["birth"],
                                      "SEX": g["sex"], "_site": g["site_key"], "_country": g["country"],
                                      "_event": g[col], "_first": g["first"], "_last": g["last"]}))
        edc = pd.concat(recs, ignore_index=True)
        edc["_deliver"] = edc["_event"] + edc["_site"].map(site_lag) + r.integers(0, 3, len(edc))
        has = r.random(len(edc)) < F["comment_share"]
        edc["COMMENT"] = np.where(has, r.choice(BENIGN, len(edc)), "")
        edc["_phi_pick"] = r.random(len(edc)) < 0.3
        self.edc = edc.sort_values(["_deliver", "STUDYID", "SUBJID"], kind="stable").reset_index(drop=True)

    def _protocols(self) -> None:
        self.protocols = []
        for sid, s in self.studies.items():
            self.protocols.append({"study": sid, "version": 1, "day": 0, "target": s["target"], "lpi_day": s["lpi_day"],
                                   "min_age": s["min_age"], "max_age": s["max_age"], "text": protocol_text(s)})
        for i in self.incidents:
            if i.kind != "protocol_amendment":
                continue
            prev = max((v for v in self.protocols if v["study"] == i.p["study"]), key=lambda v: v["version"])
            v = dict(prev, version=prev["version"] + 1, day=i.p["day"], target=i.p["target"],
                     lpi_day=prev["lpi_day"] + i.p["lpi_shift"])
            v["text"] = amendment_text(self.studies[i.p["study"]], v, prev, i.p["phrasing"])
            self.protocols.append(v)

    # ---------------------------------------------------------------- what the vendors send
    def _code(self, site_keys: pd.Series, day: int | pd.Series) -> pd.Series:
        st = self.sites.set_index("site_key")
        old, new, remap = (site_keys.map(st["code"]), site_keys.map(st["new_code"]), site_keys.map(st["remap_day"]))
        return old.where(np.asarray(day) < remap, new)

    def _eff_day(self, feed: str, df: pd.DataFrame) -> pd.Series:
        eff = df["_deliver"].copy()
        for i in self.incidents:
            if i.kind == "late_feed" and i.p["feed"] == feed:
                m = (df["_country"] == i.p["country"]) & (eff >= i.p["start"]) & (eff < i.p["start"] + i.p["days"])
                eff = eff.where(~m, eff + i.p["delay"])
        return eff

    def _index(self) -> None:
        self._groups: dict[str, dict] = {}
        self._clean: dict[str, tuple] = {}
        self._ctms_cache: dict[int, list] = {}
        st = self.sites.set_index("site_key")
        for feed, src in (("irt", self.irt), ("edc", self.edc)):
            eff = self._eff_day(feed, src)
            src["_eff"] = eff
            src["_old"] = src["_site"].map(st["code"]).to_numpy(dtype=object)
            src["_new"] = src["_site"].map(st["new_code"]).to_numpy(dtype=object)
            src["_remap"] = src["_site"].map(st["remap_day"]).to_numpy()
            self._groups[feed] = {(c, int(d)): (g.index.to_numpy(), int(g["_deliver"].max()))
                                  for (c, d), g in src.groupby(["_country", "_eff"])}
        # vendors send a daily IRT file per country with open sites, empty on a quiet day (a heartbeat), so a
        # missing file means a late feed, not a quiet one
        first_open = self.sites.groupby("country")["act"].min()
        empty = np.array([], dtype=int)
        for c, a in first_open.items():
            for day in range(int(a), self.days + 1):
                eff = day
                for i in self.incidents:
                    if i.kind == "late_feed" and i.p["feed"] == "irt" and i.p["country"] == c \
                            and i.p["start"] <= day < i.p["start"] + i.p["days"]:
                        eff = day + i.p["delay"]
                key = (c, eff)
                idx, base = self._groups["irt"].get(key, (empty, day))
                self._groups["irt"][key] = (idx, max(base, day))

    def deliveries(self, lo: int, hi: int, fx: Fixes) -> list[File]:
        """Every file that arrives in (lo, hi], with the incidents active on its delivery day applied."""
        out: list[File] = []
        for feed in ("irt", "edc"):
            for (country, day), (idx, base) in self._groups[feed].items():
                if lo < day <= hi:
                    f = self._render(feed, country, day, idx, fx)
                    f.extract_day = base
                    out.append(f)
        for day in range(lo + 1, hi + 1):
            if day % self.W["feeds"]["ctms_every_days"] == 0 or day == 1:
                out.extend(self._ctms(day))
        for i in self.incidents:
            bag = fx.corrupted.setdefault(i.id, {})
            if i.kind == "duplicate_resend" and lo < i.p["day"] <= hi:
                src = self.irt if i.p["feed"] == "irt" else self.edc
                m = (src["_country"] == i.p["country"]) & (src["_eff"] >= i.p["day"] - i.p["lookback"]) \
                    & (src["_eff"] < i.p["day"])
                f = self._render(i.p["feed"], i.p["country"], i.p["day"], src.index[m].to_numpy(), fx, suffix="#resend")
                bag[f.id] = None
                out.append(f)
            fixed = fx.fixed.get(i.id)
            if fixed is not None and lo < fixed <= hi:
                if i.kind == "duplicate_resend":
                    out.append(File(f"{i.id}#cleanup", i.p["feed"], i.p["country"], fixed, pd.DataFrame(),
                                    deletes=list(bag)))
                elif i.kind in ("date_format", "column_rename"):
                    for fid, clean in bag.items():
                        out.append(File(f"{fid}#fix", i.p["feed"], i.p["country"], fixed, clean, replaces=[fid]))
        for v in self.protocols:
            if lo < max(v["day"], 1) <= hi:
                df = pd.DataFrame([{"STUDYID": v["study"], "VERSION": v["version"], "EFFECTIVE": iso(v["day"]),
                                    "TEXT": v["text"]}])
                out.append(File(f"protocol:{v['study']}:v{v['version']}", "protocol", "", max(v["day"], 1), df))
        return sorted(out, key=lambda f: (f.day, f.feed, f.country, f.id))

    def _render(self, feed: str, country: str, day: int, idx, fx: Fixes, suffix: str = "") -> File:
        fid = f"{feed}:{country}:{day}{suffix}"
        key = fid
        if key not in self._clean:
            cols = ["STUDYID", "SITEID", "SUBJID", "RANDDT", "ARM"] if feed == "irt" else \
                ["STUDYID", "SITEID", "SUBJID", "RFICDTC", "DSDECOD", "DSSTDTC", "BRTHDTC", "SEX", "COMMENT"]
            g = (self.irt if feed == "irt" else self.edc).iloc[idx]
            g = g.assign(SITEID=np.where(day < g["_remap"].to_numpy(), g["_old"].to_numpy(), g["_new"].to_numpy()))
            self._clean[key] = (g[cols].reset_index(drop=True), g)
        clean, g = self._clean[key]
        out = clean
        if feed == "edc" and not suffix:
            out = self._phi(out, g, country, day, fx)
        if not suffix:
            for i in self.incidents:
                if i.p.get("feed") != feed or i.p.get("country") != country or not fx.active(i, day):
                    continue
                if i.kind == "date_format":
                    out = out.copy()
                    for c in DATE_COLS[feed]:
                        out[c] = pd.to_datetime(out[c]).dt.strftime("%d/%m/%Y")
                    fx.corrupted.setdefault(i.id, {})[fid] = clean
                elif i.kind == "column_rename":
                    out = out.rename(columns={i.p["column"]: i.p["to"]})
                    fx.corrupted.setdefault(i.id, {})[fid] = clean
        return File(fid, feed, country, day, out)

    def _phi(self, df: pd.DataFrame, g: pd.DataFrame, country: str, day: int, fx: Fixes) -> pd.DataFrame:
        incs = [i for i in self.incidents if i.kind == "phi_free_text" and i.p["country"] == country
                and fx.active(i, day)]
        if not incs:
            return df
        df = df.copy()
        pick = g["_phi_pick"].to_numpy()
        for j in range(len(df)):
            if not pick[j]:
                continue
            row = g.iloc[j]
            text, ids = phi_comment(row, incs[0].p["style"], rng_for(self.seed, "phi", row["SUBJID"], row["DSDECOD"]))
            df.iat[j, df.columns.get_loc("COMMENT")] = text
            self.phi_truth[(row["SUBJID"], row["DSDECOD"])] = ids
        return df

    def _ctms(self, day: int) -> list[File]:
        if day not in self._ctms_cache:
            self._ctms_cache[day] = self._ctms_build(day)
        return self._ctms_cache[day]

    def _ctms_build(self, day: int) -> list[File]:
        st = self.sites[(~self.sites["new_country"]) | (day >= self.sites["act"] - 14)]
        code = self._code(st["site_key"], day)
        prev = np.where(day >= st["remap_day"], st["code"], "")
        df = pd.DataFrame({"STUDYID": st["study"], "SITEID": code, "COUNTRY": st["country"],
                           "SITESTAT": np.where(st["act"] <= day, "ACTIVE", "PLANNED"),
                           "ACTDT": [iso(a) if a <= day else "" for a in st["act"]], "PREV_SITEID": prev})
        return [File(f"ctms:{c}:{day}", "ctms", c, day, g.reset_index(drop=True))
                for c, g in df.groupby("COUNTRY", sort=True)]

    # ---------------------------------------------------------------- truth
    def protocol_at(self, study: str, day: int) -> dict:
        return max((v for v in self.protocols if v["study"] == study and v["day"] <= day), key=lambda v: v["version"])

    def truth(self, day: int, A: dict) -> dict:
        """What really happened by `day`, and the alerts a perfect pipeline would raise."""
        p, rw = self.participants, self.W["recent_window_days"]
        rnd = p[p["randomised"] & (p["rand_day"] <= day)]
        studies = {}
        for sid in self.studies:
            g = rnd[rnd["study"] == sid]
            prot = self.protocol_at(sid, day)
            n, recent = len(g), int((g["rand_day"] > day - rw).sum())
            studies[sid] = {"randomised": n, "recent": recent, "target": prot["target"], "lpi_day": prot["lpi_day"],
                            "at_risk": at_risk(n, recent / rw, prot["target"], prot["lpi_day"], day, A),
                            "by_country": g.groupby("country").size().to_dict()}
        last = rnd.groupby("site_key")["rand_day"].max()
        st = self.sites
        open_long = st[st["act"] <= day - A["alerts"]["site_min_active_days"]]
        stalled = {k for k in open_long["site_key"] if last.get(k, -10 ** 6) <= day - A["alerts"]["site_stall_days"]}
        dec = p[p["decided"] <= day]
        sf = {sid: float((~g["randomised"]).mean()) if len(g) else None for sid, g in dec.groupby("study")}
        return {"studies": studies, "stalled": stalled, "screen_fail": sf}


def at_risk(n: float, rate: float, target: int, lpi_day: int, day: int, A: dict) -> bool:
    if n >= target:
        return False
    if rate <= 0:
        return True
    return day + (target - n) / rate > lpi_day + A["alerts"]["lpi_tolerance_days"]


# -------------------------------------------------------------------- documents and free text
def protocol_text(s: dict) -> str:
    return "\n\n".join([
        f"Protocol {s['id']}. A randomised, double-blind, placebo-controlled phase 3 study in {s['indication']}.",
        f"Population. Participants aged {s['min_age']} to {s['max_age']} years with a confirmed diagnosis of "
        f"{s['indication']} and inadequate response to standard of care.",
        f"Sample size. Target enrolment: {s['target']} participants, randomised 1:1 to active or placebo.",
        f"Timeline. Last participant in by study day {s['lpi_day']}. Primary endpoint assessed at week 24.",
        "Data. Randomisation is recorded in the IRT system; participant status in the EDC system.",
    ])


def amendment_text(s: dict, v: dict, prev: dict, phrasing: str) -> str:
    if phrasing == "standard":
        body = (f"Sample size. Target enrolment: {v['target']} participants, randomised 1:1 to active or placebo.\n\n"
                f"Timeline. Last participant in by study day {v['lpi_day']}. Primary endpoint assessed at week 24.")
    else:  # how a medical writer may phrase it; nothing in it matches the fields the extractor was built for
        weeks = (v["lpi_day"] - prev["lpi_day"]) // 7
        body = (f"Sample size. Following the blinded interim review, the sample size is increased to approximately "
                f"{v['target']} randomised participants.\n\n"
                f"Timeline. The recruitment period is extended by {weeks} weeks; the primary endpoint is unchanged.")
    return "\n\n".join([f"Protocol {s['id']}, amendment {v['version'] - 1}. Supersedes version {prev['version']}.",
                        f"Population. Participants aged {s['min_age']} to {s['max_age']} years with a confirmed "
                        f"diagnosis of {s['indication']} and inadequate response to standard of care.", body])


def phi_comment(row, style: str, r: np.random.Generator) -> tuple[str, list[str]]:
    first, last = row["_first"], row["_last"]
    b = date.fromisoformat(row["BRTHDTC"])
    if style == "plain":
        t = int(r.integers(0, 2))
        if t == 0:
            dob = b.strftime("%d/%m/%Y")
            return f"Patient {first} {last}, DOB {dob}, called to reschedule", [f"{first} {last}", dob]
        return f"{first} {last} (born {b.isoformat()}) rescreened after flare", [f"{first} {last}", b.isoformat()]
    t = int(r.integers(0, 3))  # shorthand: how site staff actually type
    suf = {1: "st", 2: "nd", 3: "rd"}.get(b.day if b.day < 20 else b.day % 10, "th")
    if t == 0:
        dob = f"{b.day}{suf} {MONTHS[b.month - 1]} {b.year}"
        return f"pt {first[0]}.{last[0]}. dob {dob} rescreen ok", [f"{first[0]}.{last[0]}.", dob]
    if t == 1:
        return f"subj {first.lower()} {last.lower()} prefers mornings", [f"{first.lower()} {last.lower()}"]
    dob = f"{b.day} {MONTHS[b.month - 1][:3]} {str(b.year)[2:]}"
    return f"initials {first[0]}{last[0]}, d.o.b {dob}", [f"{first[0]}{last[0]}", dob]
