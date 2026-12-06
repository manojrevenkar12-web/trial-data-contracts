import pandas as pd

from tdc.config import contracts
from tdc.ingest.contracts import validate, validate_batch

STUDIES = {"AD301", "MS302"}
GOOD = [["AD301", "FR001", "AD301-00001", "2026-03-02", "A"], ["MS302", "FR002", "MS302-00007", "2026-03-03", "B"]]
COLS = ["STUDYID", "SITEID", "SUBJID", "RANDDT", "ARM"]


def rules(v):
    return {(x.rule, x.column) for x in v}


def test_a_clean_delivery_passes():
    assert validate(pd.DataFrame(GOOD, columns=COLS), contracts()["irt"], STUDIES) == []


def test_day_first_dates_unknown_study_and_bad_codes_are_caught():
    bad = [["AD999", "FR-001", "AD301-00001", "25/03/2026", "C"]]
    v = validate(pd.DataFrame(bad, columns=COLS), contracts()["irt"], STUDIES)
    assert rules(v) == {("enum", "STUDYID"), ("pattern", "SITEID"), ("date_format", "RANDDT"), ("enum", "ARM")}


def test_a_renamed_column_is_a_missing_required_column():
    df = pd.DataFrame(GOOD, columns=COLS).rename(columns={"RANDDT": "RAND_DATE"})
    assert ("missing_column", "RANDDT") in rules(validate(df, contracts()["irt"], STUDIES))


def test_a_contract_change_admits_a_new_code_pattern():
    df = pd.DataFrame([["AD301", "BR-001", "AD301-00001", "2026-03-02", "A"]], columns=COLS)
    assert validate(df, contracts()["irt"], STUDIES)
    assert validate(df, contracts()["irt"], STUDIES, {"SITEID": [r"^[A-Z]{2}-[0-9]{3}$"]}) == []


def test_batch_checks_give_the_same_answer_as_one_file_at_a_time():
    a = pd.DataFrame(GOOD, columns=COLS)
    b = a.assign(RANDDT=["02/03/2026", "2026-03-03"])
    c = a.drop(columns=["ARM"])
    got = validate_batch([("a", a), ("b", b), ("c", c)], contracts()["irt"], STUDIES)
    for fid, df in (("a", a), ("b", b), ("c", c)):
        assert rules(got[fid]) == rules(validate(df, contracts()["irt"], STUDIES))
    assert got["b"][0].rows == 1


def test_protocol_fields_must_parse_and_be_in_range():
    C = contracts()["protocol"]
    ok = pd.DataFrame([{"STUDYID": "AD301", "VERSION": 2, "TARGET_N": 800, "LPI_DAY": 240, "MIN_AGE": 12}])
    assert validate(ok, C, STUDIES) == []
    bad = ok.assign(TARGET_N=[None], LPI_DAY=[99999])
    assert rules(validate(bad, C, STUDIES)) == {("required", "TARGET_N"), ("range", "LPI_DAY")}
