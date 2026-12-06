"""Writes one sample's loaded raw tables (and the protocol fields in force) to a DuckDB file, so the real `dbt build`
runs on what the lab loaded. CI does this, then runs dbt against it."""
from __future__ import annotations

import sys
from pathlib import Path

from ..config import agent, lab, world
from ..paths import ROOT
from ..world.trials import Trials
from .sim import run
from .study import designs


def land(path: str, seed: int = 1, design: str = "platform") -> Path:
    W, A, L = world(), agent(), lab()
    T = Trials(W, "dev", seed)
    keep: dict = {}
    run(T, designs(L)[design], A, L, design, keep=keep)
    pipe = keep["pipe"]
    out = Path(path) if Path(path).is_absolute() else ROOT / path
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    pipe.con.execute(f"attach '{out}' as landed").fetchall()
    for t in ("raw_irt", "raw_edc", "raw_ctms", "protocol_in_force"):
        pipe.con.execute(f"create table landed.{t} as select * from {t}").fetchall()
    pipe.con.execute("detach landed").fetchall()
    n = pipe.con.execute("select count(*) from raw_irt").fetchall()[0][0]
    print(f"landed {n} randomisations from seed {seed} ({design}) into {out}", file=sys.stderr)
    return out
