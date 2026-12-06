"""Runs the dbt project's SQL inside the lab, hundreds of times per sample, without dbt's start-up cost.

The models, macros and vars are the dbt project's own files (warehouse/). This renders them with the same Jinja
functions dbt provides (ref, source, var, config, is_incremental, target) and executes them in DuckDB in dependency
order. CI also runs the real `dbt build` on a lab-built warehouse, so both paths execute the same SQL."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

import jinja2
import yaml

from ..paths import WAREHOUSE

REF = re.compile(r"ref\(\s*'(\w+)'\s*\)")


@dataclass(frozen=True)
class Model:
    name: str
    layer: str
    sql: str
    materialized: str
    deps: tuple[str, ...]


@cache
def project() -> tuple[dict, tuple[Model, ...], str]:
    cfg = yaml.safe_load((WAREHOUSE / "dbt_project.yml").read_text(encoding="utf-8"))
    layers = cfg["models"]["trial_data_contracts"]
    macros = "\n".join(p.read_text(encoding="utf-8") for p in sorted((WAREHOUSE / "macros").glob("*.sql")))
    models = []
    for p in sorted((WAREHOUSE / "models").rglob("*.sql")):
        layer = p.parent.name
        sql = p.read_text(encoding="utf-8")
        mat = layers[layer]["+materialized"]
        m = re.search(r"config\(\s*materialized\s*=\s*'(\w+)'", sql)
        if m:
            mat = m.group(1)
        models.append(Model(p.stem, layer, sql, mat, tuple(sorted(set(REF.findall(sql))))))
    return cfg, tuple(_order(models)), macros


def _order(models: list[Model]) -> list[Model]:
    by, done, out = {m.name: m for m in models}, set(), []

    def visit(n: str, path: tuple = ()) -> None:
        if n in done:
            return
        if n in path:
            raise ValueError(f"cycle in models: {path + (n,)}")
        for d in by[n].deps:
            visit(d, path + (n,))
        done.add(n)
        out.append(by[n])

    for m in models:
        visit(m.name)
    return out


class _Target:
    def __init__(self, kind: str):
        self.type = kind


@cache
def _template(name: str, target: str):
    """Compiled once per model and target; vars are read at render time, so a new as_of date costs no compile."""
    cfg, ms, macros = project()
    model = next(m for m in ms if m.name == name)
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    state: dict = {}

    def var(key, default=None):
        merged = state["vars"]
        if key in merged:
            return merged[key]
        if default is not None:
            return default
        raise KeyError(f"var {key} is not set")

    env.globals.update(var=var, ref=lambda n: n, source=lambda s, t: t, config=lambda **kw: "",
                       is_incremental=lambda: False, target=_Target(target), this=model.name)
    return env.from_string(macros + "\n" + model.sql), state


def render(model: Model, vars_: dict, target: str = "duckdb") -> str:
    cfg = project()[0]
    tpl, state = _template(model.name, target)
    state["vars"] = {**cfg["vars"], **vars_}
    return tpl.render().strip()


def models() -> tuple[Model, ...]:
    return project()[1]


def build(con, vars_: dict) -> dict[str, int]:
    """Creates every model in order; returns rows per model (used for the modelled warehouse cost)."""
    rows = {}
    for m in models():
        sql = render(m, vars_)
        kind = "view" if m.materialized == "view" else "table"
        con.execute(f"create or replace {kind} {m.name} as {sql}").fetchall()
        if kind == "table":
            rows[m.name] = con.execute(f"select count(*) from {m.name}").fetchall()[0][0]
    return rows
