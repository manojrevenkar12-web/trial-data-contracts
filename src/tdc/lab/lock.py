"""Held-out runs once. The lock records hashes of the held-out report and every file that decides behaviour."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from ..paths import CONFIG, CONTRACTS, REPORTS, ROOT, WAREHOUSE

LOCK = REPORTS / "heldout.lock"


def decision_files() -> list[Path]:
    """The world, the contracts, the models, the agent, the designs and the claims. Reporting, the service, the
    console, orchestration and infrastructure code are not."""
    src = ROOT / "src" / "tdc"
    files = [p for p in sorted(src.rglob("*.py"))
             if ("lab" not in p.parts or p.name in ("study.py", "sim.py")) and p.name != "cli.py"
             and "service" not in p.parts]
    sql = sorted((WAREHOUSE / "models").rglob("*.sql")) + sorted((WAREHOUSE / "macros").glob("*.sql"))
    return [CONFIG / "world.yml", CONFIG / "lab.yml", CONFIG / "evals.yml", CONFIG / "agent.yml",
            *sorted(CONTRACTS.glob("*.yml")), WAREHOUSE / "dbt_project.yml", *sql, *files]


def _rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write() -> dict:
    lock = {"locked_at": datetime.now(UTC).isoformat(timespec="seconds"), "report": _sha(REPORTS / "heldout.json"),
            "decision_files": {_rel(p): _sha(p) for p in decision_files()}}
    LOCK.write_text(json.dumps(lock, indent=1) + "\n", encoding="utf-8")
    return lock


def check() -> list[str]:
    if not LOCK.exists():
        return []
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    out = []
    if _sha(REPORTS / "heldout.json") != lock["report"]:
        out.append("reports/heldout.json changed after the held-out run")
    for rel, h in lock["decision_files"].items():
        p = ROOT / rel
        if not p.exists() or _sha(p) != h:
            out.append(f"{rel} changed after the held-out run")
    for extra in sorted({_rel(p) for p in decision_files()} - set(lock["decision_files"])):
        out.append(f"{extra} was added after the held-out run")
    return out
