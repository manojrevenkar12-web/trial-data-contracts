from fastapi.testclient import TestClient

from tdc.service.app import app

c = TestClient(app)
GOOD = "STUDYID,SITEID,SUBJID,RANDDT,ARM\nAD301,FR001,AD301-00001,2026-03-02,A\n"


def test_health_lists_the_contracts():
    assert c.get("/v1/health").json() == {"status": "ok", "contracts": ["ctms", "edc", "irt", "protocol"]}


def test_a_vendor_can_check_a_file_before_sending_it():
    ok = c.post("/v1/contracts/irt/validate", json={"csv": GOOD}).json()
    assert ok["accepted"] and ok["rows"] == 1
    bad = c.post("/v1/contracts/irt/validate", json={"csv": GOOD.replace("2026-03-02", "02/03/2026")}).json()
    assert not bad["accepted"] and bad["violations"] == [{"rule": "date_format", "column": "RANDDT", "rows": 1}]


def test_unknown_feeds_and_non_csv_are_refused():
    assert c.post("/v1/contracts/lab/validate", json={"csv": GOOD}).status_code == 404
    assert c.post("/v1/contracts/irt/validate", json={"csv": ""}).status_code == 422


def test_redaction_endpoint():
    out = c.post("/v1/privacy/redact", json={"text": "Patient Marie Martin, DOB 16/03/1958, called"}).json()
    assert out["spans_removed"] == 2 and "Marie" not in out["text"]
