import numpy as np

from tdc.ai.index import ProtocolIndex
from tdc.ai.warning import grounded, invent, narrative


def test_a_narrative_with_an_invented_number_is_stopped():
    e = {"randomised": 412.0, "recent": 30.0, "target": 720, "lpi_day": 230}
    text, payload = narrative("AD301", e, 140, 28, None)
    assert grounded(text, payload)
    r = np.random.default_rng(0)
    assert not grounded(invent(text, r), payload)


def test_versioned_retrieval_returns_the_amendment(platform, W):
    import duckdb

    from tdc.world.trials import amendment_text, protocol_text

    s = next(x for x in W["studies"] if x["id"] == "MS302")
    ix = ProtocolIndex(duckdb.connect())
    ix.add("MS302", 1, 0, protocol_text(s), versioned=True)
    v1 = {"version": 1, "target": 900, "lpi_day": 250}
    ix.add("MS302", 2, 105, amendment_text(s, {**v1, "version": 2, "target": 1020, "lpi_day": 271}, v1, "narrative"),
           versioned=True)
    q = "What is the current target enrolment for MS302?"
    assert "1020" in ix.search("MS302", q, 140)[0]["text"]
    assert "900" in ix.search("MS302", q, 100)[0]["text"]      # not yet in force on day 100
