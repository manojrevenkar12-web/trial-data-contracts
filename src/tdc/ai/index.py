"""The protocol vector index: chunked protocol documents with study, version and effective-date metadata, searched by
cosine similarity inside the warehouse.

Embeddings here are feature-hashed word and bigram counts so the lab runs offline and deterministically. On Snowflake
the same table holds VECTOR(FLOAT, 768) columns filled by Cortex EMBED_TEXT_768 and the query uses
VECTOR_COSINE_SIMILARITY; the metadata filter and version rule below are the part that matters and stay the same."""
from __future__ import annotations

import re
import zlib

import numpy as np

DIM = 512
TOKEN = re.compile(r"[a-z0-9]+")


def embed(text: str) -> list[float]:
    toks = TOKEN.findall(text.lower())
    v = np.zeros(DIM, dtype=np.float32)
    for t in toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]:
        h = zlib.crc32(t.encode())
        v[h % DIM] += 1.0 if (h >> 16) & 1 else -1.0
    n = float(np.linalg.norm(v))
    return (v / n if n else v).tolist()


def chunks(text: str) -> list[tuple[str, str]]:
    """Paragraphs, each tagged with its section word ("Sample size", "Timeline", ...)."""
    out = []
    for para in [p.strip() for p in text.split("\n\n") if p.strip()]:
        head = para.split(".")[0] if "." in para[:40] else "Header"
        out.append((head, para))
    return out


class ProtocolIndex:
    def __init__(self, con):
        self.con = con
        con.execute(f"create table if not exists vec_protocol_chunks (study_id varchar, version integer, "
                    f"effective_day integer, section varchar, text varchar, embedding float[{DIM}])").fetchall()

    def add(self, study: str, version: int, effective_day: int, text: str, versioned: bool) -> int:
        rows = [(study, version if versioned else 0, effective_day if versioned else 0, sec, para, embed(para))
                for sec, para in chunks(text)]
        self.con.executemany("insert into vec_protocol_chunks values (?, ?, ?, ?, ?, ?)", rows).fetchall()
        return len(rows)

    def search(self, study: str, question: str, as_of_day: int, k: int = 3, versioned: bool = True) -> list[dict]:
        """Top-k chunks for one study. Versioned: the best hit names a section, and the newest version of that section
        in force by `as_of_day` is returned first, even when an amendment words it so differently that similarity
        alone would not rank it. Unversioned: similarity alone decides, so an old paragraph can win."""
        q = embed(question)
        rows = self.con.execute(
            f"select version, section, text, array_cosine_similarity(embedding, ?::float[{DIM}]) as score "
            f"from vec_protocol_chunks where study_id = ? and effective_day <= ? order by score desc, text limit ?",
            [q, study, as_of_day, k]).fetchall()
        hits = [{"version": v, "section": s, "text": t, "score": float(sc)} for v, s, t, sc in rows]
        if versioned and hits:
            top = hits[0]["section"]
            newest = self.con.execute(
                "select version, section, text from vec_protocol_chunks where study_id = ? and section = ? "
                "and effective_day <= ? order by version desc limit 1", [study, top, as_of_day]).fetchall()
            newest = newest[0] if newest else None
            if newest and newest[0] > hits[0]["version"]:
                hits = [{"version": newest[0], "section": newest[1], "text": newest[2], "score": None}, *hits]
        return hits
