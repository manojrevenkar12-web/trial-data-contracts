from datetime import date

import numpy as np
import pandas as pd

from tdc.ingest.privacy import leaked, redact, subject_key, year_only
from tdc.world.trials import phi_comment

ROW = pd.Series({"_first": "Marie", "_last": "Martin", "BRTHDTC": date(1958, 3, 16).isoformat()})


def test_the_development_ways_of_writing_identifiers_are_redacted():
    for seed in range(20):
        text, ids = phi_comment(ROW, "plain", np.random.default_rng(seed))
        red, n = redact(text)
        assert n >= 2 and not leaked(red, ids), red


def test_shorthand_written_by_site_staff_gets_past_the_rules():
    """A known limit, reported in the README: the scanner is rules built for the development data."""
    leaks = 0
    for seed in range(30):
        text, ids = phi_comment(ROW, "shorthand", np.random.default_rng(seed))
        leaks += leaked(redact(text)[0], ids)
    assert leaks > 0


def test_ordinary_site_comments_are_left_alone():
    for text in ("Visit window extended per investigator", "Rescreen approved by medical monitor"):
        assert redact(text) == (text, 0)


def test_keys_are_stable_salted_and_not_the_id():
    a = subject_key("AD301-00001", "s1")
    assert a == subject_key("AD301-00001", "s1") != subject_key("AD301-00001", "s2")
    assert "AD301" not in a and len(a) == 16
    assert year_only("1958-03-16") == "1958"
