import pandas as pd
import pytest

from tdc.config import agent, contracts, lab, world
from tdc.ingest.pipeline import Pipeline
from tdc.world.trials import File, Trials


@pytest.fixture(scope="session")
def W():
    return world()


@pytest.fixture(scope="session")
def A():
    return agent()


@pytest.fixture(scope="session")
def L():
    return lab()


@pytest.fixture(scope="session")
def dev_world(W):
    return Trials(W, "dev", 1)


@pytest.fixture(scope="session")
def heldout_world(W):
    return Trials(W, "heldout", 101)


@pytest.fixture
def platform(L, W):
    return Pipeline(dict(L["designs"]["platform"]), contracts(), {s["id"]: s for s in W["studies"]}, "test-salt")


@pytest.fixture
def etl(L, W):
    return Pipeline(dict(L["designs"]["nightly_etl"]), contracts(), {s["id"]: s for s in W["studies"]}, "test-salt")


def irt(rows, fid="irt:FR:10", country="FR", day=10):
    df = pd.DataFrame(rows, columns=["STUDYID", "SITEID", "SUBJID", "RANDDT", "ARM"])
    return File(fid, "irt", country, day, df)


def ctms(rows, fid="ctms:FR:7", country="FR", day=7):
    df = pd.DataFrame(rows, columns=["STUDYID", "SITEID", "COUNTRY", "SITESTAT", "ACTDT", "PREV_SITEID"])
    return File(fid, "ctms", country, day, df)


def protocol(study="AD301", version=1, day=0, text=None, W=None):
    from tdc.world.trials import iso, protocol_text

    s = next(x for x in W["studies"] if x["id"] == study)
    df = pd.DataFrame([{"STUDYID": study, "VERSION": version, "EFFECTIVE": iso(day), "TEXT": text or protocol_text(s)}])
    return File(f"protocol:{study}:v{version}", "protocol", "", max(day, 1), df)
