from conftest import ctms, irt, protocol

from tdc.ingest.privacy import subject_key
from tdc.warehouse import runner
from tdc.world.trials import amendment_text

SITES = [["AD301", "FR001", "FR", "ACTIVE", "2026-01-10", ""], ["AD301", "FR002", "FR", "ACTIVE", "2026-01-12", ""]]
RAND = [["AD301", "FR001", "AD301-00001", "2026-02-02", "A"], ["AD301", "FR002", "AD301-00002", "2026-02-03", "B"]]


def _count(p, day=40):
    p.build(day, 28)
    return p.con.execute("select coalesce(sum(randomised), 0) from mart_study_enrolment").fetchall()[0][0]


def _setup(p, W):
    p.ingest_many([ctms(SITES), protocol(W=W)])


def test_a_resent_file_is_counted_once_on_the_platform_and_twice_today(platform, etl, W):
    for p in (platform, etl):
        _setup(p, W)
        p.ingest_many([irt(RAND), irt(RAND, fid="irt:FR:12#resend", day=12)])
    assert _count(platform) == 2
    assert _count(etl) == 4
    assert any(s.rule == "duplicate" for s in platform.signals)


def test_a_broken_file_is_held_back_whole_and_reported(platform, W):
    _setup(platform, W)
    bad = [r[:3] + ["02/02/2026"] + r[4:] for r in RAND]
    platform.ingest_many([irt(bad)])
    assert _count(platform) == 0
    assert "irt:FR:10" in platform.quarantine
    assert {s.rule for s in platform.signals} == {"date_format"}


def test_today_reads_day_first_dates_month_first(etl, W):
    _setup(etl, W)
    etl.ingest_many([irt([["AD301", "FR001", "AD301-00001", "02/03/2026", "A"]])])
    etl.build(90, 28)
    assert str(etl.con.execute("select rand_date from fct_randomisations").fetchall()[0][0]) == "2026-02-03"


def test_a_renamed_site_keeps_its_history_on_the_platform_and_loses_it_today(platform, etl, W):
    renamed = [["AD301", "FRA001", "FR", "ACTIVE", "2026-01-10", "FR001"], SITES[1]]
    late = [["AD301", "FRA001", "AD301-00003", "2026-02-20", "A"]]
    for p in (platform, etl):
        _setup(p, W)
        p.ingest_many([irt(RAND)])
        p.ingest_many([ctms(renamed, fid="ctms:FR:21", day=21), irt(late, fid="irt:FR:21", day=21)])
    assert _count(platform, 60) == 3
    assert _count(etl, 60) == 2      # FR001's history no longer joins a site
    assert any(s.rule == "renamed" for s in platform.signals)


def test_a_contract_change_replays_what_it_held_back(platform, W):
    _setup(platform, W)
    br_sites = [["AD301", "BR-001", "BR", "ACTIVE", "2026-03-10", ""]]
    br = [["AD301", "BR-001", "AD301-00009", "2026-03-20", "A"]]
    platform.ingest_many([ctms(br_sites, fid="ctms:BR:77", country="BR", day=77),
                          irt(br, fid="irt:BR:80", country="BR", day=80)])
    assert len(platform.quarantine) == 2
    for feed in ("irt", "ctms"):
        platform.allow_pattern(feed, "SITEID", r"^[A-Z]{2}-[0-9]{3}$", 90)
    assert not platform.quarantine and _count(platform, 100) == 1


def test_nothing_ai_facing_holds_a_birth_date_or_a_raw_id(platform, W):
    import pandas as pd

    from tdc.world.trials import File

    _setup(platform, W)
    edc = pd.DataFrame([["AD301", "FR001", "AD301-00001", "2026-01-20", "RANDOMIZED", "2026-02-02", "1958-03-16", "F",
                         "Patient Marie Martin, DOB 16/03/1958, called to reschedule"]],
                       columns=["STUDYID", "SITEID", "SUBJID", "RFICDTC", "DSDECOD", "DSSTDTC", "BRTHDTC", "SEX",
                                "COMMENT"])
    platform.ingest_many([File("edc:FR:20", "edc", "FR", 20, edc)])
    platform.build(40, 28)
    sid, birth, comment = platform.con.execute("select subject_id, birth, comment from mart_subject_ai").fetchall()[0]
    assert sid == subject_key("AD301-00001", "test-salt") and birth == "1958"
    assert "Marie" not in comment and "1958" not in comment
    assert any(s.rule == "pii" for s in platform.signals)


def test_an_amendment_the_extractor_cannot_read_leaves_the_last_version_in_force(platform, W):
    s = next(x for x in W["studies"] if x["id"] == "AD301")
    v1 = {"version": 1, "target": 720, "lpi_day": 230}
    v2 = {"version": 2, "target": 800, "lpi_day": 258, "min_age": 12, "max_age": 75}
    _setup(platform, W)
    platform.ingest_many([protocol(version=2, day=50, W=W, text=amendment_text(s, v2, v1, "narrative"))])
    assert platform.protocol["AD301"]["TARGET_N"] == 720
    assert any(x.rule == "extract" for x in platform.signals)
    v3 = amendment_text(s, {**v2, "version": 3}, v1, "standard")
    platform.ingest_many([protocol(version=3, day=60, W=W, text=v3)])
    assert platform.protocol["AD301"]["TARGET_N"] == 800


def test_every_model_renders_for_both_targets_and_parses_as_snowflake_sql():
    import sqlglot

    for m in runner.models():
        assert "try_strptime" in runner.render(m, {}) or "try_" not in runner.render(m, {})
        sql = runner.render(m, {}, target="snowflake")
        assert "try_strptime" not in sql and "date_diff(" not in sql
        sqlglot.parse_one(sql, read="snowflake")


def test_models_run_in_dependency_order():
    names = [m.name for m in runner.models()]
    for m in runner.models():
        assert all(names.index(d) < names.index(m.name) for d in m.deps)
