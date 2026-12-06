from tdc.world.trials import Fixes, Trials, at_risk


def _all(T, fx, upto=210):
    out = []
    for lo in range(0, upto, 7):
        out += T.deliveries(lo, lo + 7, fx)
    return out


def test_same_seed_same_world(W, dev_world):
    T = Trials(W, "dev", 1)
    assert T.participants.equals(dev_world.participants)
    assert T.irt.drop(columns=[c for c in T.irt if c.startswith("_")]).equals(
        dev_world.irt.drop(columns=[c for c in dev_world.irt if c.startswith("_")]))


def test_every_randomisation_is_delivered_once_without_incidents(W):
    T = Trials({**W, "incidents": {"dev": [], "heldout": []}}, "dev", 2)
    files = _all(T, Fixes(), T.days + 7)
    got = sum(len(f.df) for f in files if f.feed == "irt")
    assert got == len(T.irt)


def test_day_first_dates_stop_and_are_resent_once_fixed(dev_world):
    fx = Fixes()
    inc = next(i for i in dev_world.incidents if i.kind == "date_format")
    fx.fixed[inc.id] = inc.start + 14
    files = _all(dev_world, fx)
    es = [f for f in files if f.feed == "irt" and f.country == "ES" and not f.replaces and len(f.df)]
    broken = [f for f in es if "/" in "".join(f.df["RANDDT"])]
    assert broken and all(inc.start <= f.day < inc.start + 14 for f in broken)
    fixes = [f for f in files if f.replaces]
    assert {r for f in fixes for r in f.replaces} == {f.id for f in broken}
    assert all("/" not in "".join(f.df["RANDDT"]) for f in fixes)


def test_a_late_feed_moves_files_and_heartbeats(dev_world):
    inc = next(i for i in dev_world.incidents if i.kind == "late_feed")
    days = {f.day for f in _all(dev_world, Fixes()) if f.feed == "irt" and f.country == inc.p["country"]}
    gap = [d for d in range(inc.p["start"], inc.p["start"] + inc.p["delay"]) if d not in days]
    assert len(gap) >= inc.p["delay"] - 1


def test_renamed_sites_keep_their_identity(dev_world):
    inc = next(i for i in dev_world.incidents if i.kind == "site_code_remap")
    files = _all(dev_world, Fixes(), inc.p["day"] + 14)
    after = [f for f in files if f.feed == "ctms" and f.country == "DE" and f.day >= inc.p["day"]]
    row = after[0].df.iloc[0]
    assert row["SITEID"].startswith("DEU") and row["PREV_SITEID"].startswith("DE")
    assert dev_world.site_lookup[(row["STUDYID"], row["SITEID"])] == \
        dev_world.site_lookup[(row["STUDYID"], row["PREV_SITEID"])]


def test_amendments_change_the_truth(dev_world, A):
    inc = next(i for i in dev_world.incidents if i.kind == "protocol_amendment")
    before = dev_world.truth(inc.p["day"] - 1, A)["studies"][inc.p["study"]]["target"]
    after = dev_world.truth(inc.p["day"], A)["studies"][inc.p["study"]]["target"]
    assert before != after == inc.p["target"]


def test_at_risk_rule(A):
    tol = A["alerts"]["lpi_tolerance_days"]
    assert at_risk(100, 1.0, 200, 100 + 100 + tol + 1 - 1, 100, A) is False
    assert at_risk(100, 1.0, 200, 100 + 100 - tol - 1, 100, A) is True
    assert at_risk(100, 0.0, 200, 999, 100, A) is True
    assert at_risk(250, 0.0, 200, 1, 100, A) is False
