"""Pseudonymisation before anything AI-facing reads the data.

- Participant IDs become keyed hashes (HMAC-SHA256 with a salt kept outside the warehouse).
- Birth dates are cut to the year.
- Free text is scanned for names and dates and redacted. The scanner is rules, not a model; it is built for the
  ways the development data writes identifiers, and the README reports what it misses on new ways."""
from __future__ import annotations

import hashlib
import hmac
import re

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
PATTERNS = [
    ("date", re.compile(r"\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b")),
    ("date", re.compile(r"\b\d{4}-\d{2}-\d{2}\b")),
    ("date", re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{MONTH}\s+\d{{4}}\b", re.I)),
    ("name", re.compile(r"\b(?:Patient|Pt|Mr|Mrs|Ms)\.?\s+[A-Z][a-z]+\s+[A-Z][a-z]+\b")),
    ("name", re.compile(r"\b[A-Z][a-z]+\s+[A-Z][a-z]+(?=\s*(?:,|\(born|\(dob|, DOB))")),
]


def subject_key(subjid: str, salt: str) -> str:
    return hmac.new(salt.encode(), subjid.encode(), hashlib.sha256).hexdigest()[:16]


def year_only(iso_date: str) -> str:
    return iso_date[:4] if iso_date else iso_date


def redact(text: str) -> tuple[str, int]:
    """Returns the redacted text and how many spans were removed."""
    if not text:
        return text, 0
    hits = 0
    for kind, rx in PATTERNS:
        text, n = rx.subn(f"[{kind.upper()}]", text)
        hits += n
    return text, hits


def leaked(text: str, identifiers: list[str]) -> bool:
    """Truth check used only for scoring: does any real identifier survive in the text?"""
    low = (text or "").lower()
    return any(i.lower() in low for i in identifiers)
