"""Loads the YAML settings. Code holds no numbers that describe the world, the agent or the lab."""
from __future__ import annotations

import copy
from functools import cache

import yaml

from .paths import CONFIG, CONTRACTS


@cache
def _load(path: str) -> dict:
    from pathlib import Path

    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def world() -> dict:
    return copy.deepcopy(_load(str(CONFIG / "world.yml")))


def agent() -> dict:
    return copy.deepcopy(_load(str(CONFIG / "agent.yml")))


def lab() -> dict:
    return copy.deepcopy(_load(str(CONFIG / "lab.yml")))


def evals() -> dict:
    return copy.deepcopy(_load(str(CONFIG / "evals.yml")))


def contracts() -> dict[str, dict]:
    """Data contracts keyed by feed (irt, edc, ctms, protocol)."""
    out = {}
    for p in sorted(CONTRACTS.glob("*.yml")):
        c = _load(str(p))
        out[c["feed"]] = copy.deepcopy(c)
    return out
