"""HTTP service: the data contracts and the checks behind them, for vendors and study teams.

GET  /v1/health
GET  /v1/contracts                  every contract, as YAML-equivalent JSON
POST /v1/contracts/{feed}/validate  a CSV delivery -> accepted, or the violations that would hold it back
POST /v1/privacy/redact             free text -> redacted text and the number of spans removed"""
from __future__ import annotations

import io

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from ..config import contracts, world
from ..ingest.contracts import validate
from ..ingest.privacy import redact

app = FastAPI(title="trial-data-contracts", version="1.0.0")


class Delivery(BaseModel):
    csv: str


class Text(BaseModel):
    text: str


@app.get("/v1/health")
def health() -> dict:
    return {"status": "ok", "contracts": sorted(contracts())}


@app.get("/v1/contracts")
def list_contracts() -> dict:
    return {feed: {k: c[k] for k in ("id", "version", "owner", "grain", "primary_key", "on_violation", "columns")}
            for feed, c in contracts().items()}


@app.post("/v1/contracts/{feed}/validate")
def check(feed: str, body: Delivery) -> dict:
    C = contracts()
    if feed not in C or feed == "protocol":
        raise HTTPException(404, f"no file contract for feed {feed!r}; feeds: {sorted(set(C) - {'protocol'})}")
    try:
        df = pd.read_csv(io.StringIO(body.csv), dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError) as e:
        raise HTTPException(422, f"not a CSV file: {e}") from e
    v = validate(df, C[feed], {s["id"] for s in world()["studies"]})
    return {"feed": feed, "contract_version": C[feed]["version"], "rows": len(df), "accepted": not v,
            "violations": [{"rule": x.rule, "column": x.column, "rows": x.rows} for x in v]}


@app.post("/v1/privacy/redact")
def privacy(body: Text) -> dict:
    text, n = redact(body.text)
    return {"text": text, "spans_removed": n}
