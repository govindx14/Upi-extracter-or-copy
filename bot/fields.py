"""
Labeled payment-field extraction.

In addition to bare UPI IDs (handled in extractor.py), forwarded payment
messages very often look like a mini bank-detail slip:

    Bank Name: Airtel Bank
    Account Holder Name: Pradeep s Halyal
    IFSC Code: AIRP0000001
    Account number: 6361718645
    UPI ID: 6361718645-3@ybl

This module pulls out each of those "Label: value" lines so every value can
be shown to the user as its own tap-to-copy item, not just the UPI ID.

Design
------
- Parsing is done LINE BY LINE (not with one giant regex over the whole
  message). This keeps each match trivially bounded in size (a single line,
  already capped by Telegram's own message-length limit) and keeps the
  regexes themselves simple to read and safe from ReDoS.
- Label spelling varies a lot in the wild ("Account number", "A/c No.",
  "Acc No", "IFSC", "IFSC Code", "Holder Name", "Account Holder Name", ...).
  Each field type below is one regex covering the common variants, not a
  fixed whitelist of exact strings.
- If the same field appears twice with the same label (e.g. a message that
  states the account holder's name twice under slightly different labels),
  only the first occurrence is kept — we don't want to show the same value
  to the user twice.
"""

from __future__ import annotations

import re

# Defensive per-line bound (Telegram messages are already capped at 4096
# chars total, this just avoids ever regex-matching an absurdly long line).
_MAX_LINE_LENGTH = 500

# (canonical label, pattern). Each pattern anchors to a whole line:
#   <label variant> <: or -> <value>
_FIELD_DEFINITIONS: list[tuple[str, re.Pattern]] = [
    (
        "Bank Name",
        re.compile(r"^\s*bank\s*name\s*[:\-]\s*(?P<val>.+?)\s*$", re.IGNORECASE),
    ),
    (
        "Account Holder Name",
        re.compile(
            r"^\s*(?:a/?c\.?\s*holder\s*name|account\s*holder\s*name|holder\s*name|"
            r"beneficiary\s*name)\s*[:\-]\s*(?P<val>.+?)\s*$",
            re.IGNORECASE,
        ),
    ),
    (
        "IFSC Code",
        re.compile(r"^\s*ifsc(?:\s*code)?\s*[:\-]\s*(?P<val>.+?)\s*$", re.IGNORECASE),
    ),
    (
        "Account Number",
        re.compile(
            r"^\s*a(?:/?c|cc(?:ount)?)\.?\s*(?:no\.?|number)\s*[:\-]\s*(?P<val>.+?)\s*$",
            re.IGNORECASE,
        ),
    ),
    (
        "UPI ID",
        re.compile(r"^\s*upi\s*id\s*[:\-]\s*(?P<val>.+?)\s*$", re.IGNORECASE),
    ),
]

# Fixed, predictable display order regardless of the order fields appeared
# in the original forwarded message.
_FIELD_ORDER = ["Bank Name", "Account Holder Name", "IFSC Code", "Account Number", "UPI ID"]


def extract_labeled_fields(text: str) -> dict[str, str]:
    """
    Scan text line-by-line for labeled payment fields and return them as
    {canonical_label: value}, in a fixed order (Bank Name, Account Holder
    Name, IFSC Code, Account Number, UPI ID) regardless of the order they
    appeared in the source message. Missing fields are simply absent from
    the returned dict.
    """
    found: dict[str, str] = {}

    for raw_line in text.splitlines():
        line = raw_line[:_MAX_LINE_LENGTH].strip()
        if not line:
            continue
        if ":" not in line and "-" not in line:
            continue  # cheap pre-filter, every pattern needs a separator

        for label, pattern in _FIELD_DEFINITIONS:
            if label in found:
                continue  # first occurrence wins, ignore repeats
            match = pattern.match(line)
            if match:
                value = match.group("val").strip().rstrip(".,;")
                if value:
                    found[label] = value
                break

    return {label: found[label] for label in _FIELD_ORDER if label in found}


if __name__ == "__main__":
    sample = (
        "Bank Name: Airtel Bank \n"
        "Account Holder Name: Pradeep s Halyal \n"
        "IFSC Code:AIRP0000001\n"
        "Account number:6361718645\n"
        "\n"
        "UPI ID:6361718645-3@ybl\n"
        "Holder Name: Pradeep s Halyal"
    )
    for label, value in extract_labeled_fields(sample).items():
        print(f"{label}: {value!r}")
