"""
Payment-field extraction.

Forwarded payment messages come in two shapes:

1. LABELED — e.g.
       Bank Name: Airtel Bank
       Account Holder Name: Pradeep s Halyal
       IFSC Code: AIRP0000001
       Account number: 6361718645
       UPI ID: 6361718645-3@ybl

2. UNLABELED / RAW — e.g. (a bank forwarded this way with no labels at all)
       STATE BANK OF INDIA
       JADUMANI PANDA
       SBIN0064753
       40759947686

`extract_payment_items()` handles both. It goes line by line and, for each
non-empty line:
  1. Tries an explicit "Label: value" match (Bank Name, Account Holder Name,
     IFSC Code, Account Number, UPI ID — see _FIELD_DEFINITIONS).
  2. Tries a bare UPI ID anywhere in the line (identifier@handle, using the
     same email-vs-UPI logic as extractor.py).
  3. Tries an IFSC-code SHAPE match (4 letters + '0' + 6 alphanumeric —
     that's the fixed, official IFSC format, so this is a structural match,
     not a bank-name whitelist).
  4. Tries a "this whole line is just digits, 9-18 of them" match for an
     account number (9-18 digits is RBI's actual account-number length
     range in India).
  5. Tries a bank-name keyword match (contains "bank", or a well-known short
     code like "sbi", "hdfc", "icici", ...).
  6. Tries a "this looks like a person's name" shape (letters/spaces only) —
     used at most once, for the account-holder name.
  7. Falls back to just returning the line AS-IS, unlabeled.

Step 7 is the important guarantee: **every non-empty line always becomes a
copyable item**, even when nothing above recognizes what it is. That's what
makes the bot resilient to bank-detail messages that don't use any labels at
all.

Steps 3-6 are best-effort heuristics, not certainties — a line that happens
to be 10 plain digits could be an account number or someone's phone number,
for instance. Where a guess could be wrong, the trade-off favors giving the
user a labeled, easy-to-recognize item over refusing to guess; and even a
wrong label still leaves the value fully copyable.
"""

from __future__ import annotations

import re

from .extractor import extract_upi_ids

# Defensive per-line bound (Telegram messages are already capped at 4096
# chars total, this just avoids ever regex-matching an absurdly long line).
_MAX_LINE_LENGTH = 500

# --- Step 1: explicit "Label: value" lines --------------------------------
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
            r"beneficiary\s*name|name)\s*[:\-]\s*(?P<val>.+?)\s*$",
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

# Fixed, predictable display order for the (older) label-only extractor.
_FIELD_ORDER = ["Bank Name", "Account Holder Name", "IFSC Code", "Account Number", "UPI ID"]

# --- Step 3: IFSC shape (official RBI format: 4 letters, '0', 6 alnum) ----
_IFSC_RE = re.compile(r"\b([A-Za-z]{4}0[A-Za-z0-9]{6})\b")

# --- Step 5: bank-name keyword ---------------------------------------------
_BANK_KEYWORD_RE = re.compile(
    r"\b(bank|sbi|hdfc|icici|axis|pnb|kotak|idfc|rbl|boi|uco|iob|idbi|canara|"
    r"induslnd|indusind|federal|karur|dcb|citibank|hsbc|yes\s*bank)\b",
    re.IGNORECASE,
)

# --- Step 6: "looks like a person's name" ----------------------------------
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{1,60}$")


def _looks_like_account_number(line: str) -> bool:
    compact = line.replace(" ", "")
    return compact.isdigit() and 9 <= len(compact) <= 18


def _add_item(
    items: list[tuple[str | None, str]],
    seen: set[tuple[str, str]],
    label: str | None,
    value: str,
) -> None:
    key = ((label or "").lower(), value.lower())
    if key in seen or not value:
        return
    seen.add(key)
    items.append((label, value))


def extract_payment_items(text: str) -> list[tuple[str | None, str]]:
    """
    Scan every non-empty line of `text` and return an ordered list of
    (label, value) pairs — one per line — where `label` is a best-effort
    guess (or None if nothing could be guessed). Every non-empty line is
    guaranteed to produce at least one item, so nothing is ever silently
    dropped.
    """
    items: list[tuple[str | None, str]] = []
    seen: set[tuple[str, str]] = set()
    name_guessed = False

    for raw_line in text.splitlines():
        line = raw_line[:_MAX_LINE_LENGTH].strip()
        if not line:
            continue

        # 1. Explicit "Label: value"
        matched = False
        for label, pattern in _FIELD_DEFINITIONS:
            m = pattern.match(line)
            if m:
                value = m.group("val").strip().rstrip(".,;")
                if value:
                    _add_item(items, seen, label, value)
                matched = True
                break
        if matched:
            continue

        # 2. Bare UPI ID anywhere in the line
        upi_ids_in_line = extract_upi_ids(line)
        if upi_ids_in_line:
            for upi_id in upi_ids_in_line:
                _add_item(items, seen, "UPI ID", upi_id)
            continue

        # 3. IFSC shape
        ifsc_match = _IFSC_RE.search(line)
        if ifsc_match:
            _add_item(items, seen, "IFSC Code", ifsc_match.group(1).upper())
            continue

        # 4. Pure-digit line -> account number
        if _looks_like_account_number(line):
            _add_item(items, seen, "Account Number", line)
            continue

        # 5. Bank-name keyword
        if _BANK_KEYWORD_RE.search(line):
            _add_item(items, seen, "Bank Name", line)
            continue

        # 6. Looks like a person's name (best-effort, only guessed once)
        if not name_guessed and _NAME_RE.match(line):
            _add_item(items, seen, "Account Holder Name", line)
            name_guessed = True
            continue

        # 7. Fallback: unlabeled, but still copyable — nothing is dropped.
        _add_item(items, seen, None, line)

    return items


def extract_labeled_fields(text: str) -> dict[str, str]:
    """
    Older, stricter helper: only picks up explicit "Label: value" lines
    (steps 1 only), returned as {canonical_label: value} in a fixed order.
    Kept for standalone testing / reuse; the bot itself uses
    extract_payment_items() so unlabeled lines aren't lost.
    """
    found: dict[str, str] = {}

    for raw_line in text.splitlines():
        line = raw_line[:_MAX_LINE_LENGTH].strip()
        if not line:
            continue
        if ":" not in line and "-" not in line:
            continue

        for label, pattern in _FIELD_DEFINITIONS:
            if label in found:
                continue
            match = pattern.match(line)
            if match:
                value = match.group("val").strip().rstrip(".,;")
                if value:
                    found[label] = value
                break

    return {label: found[label] for label in _FIELD_ORDER if label in found}


if __name__ == "__main__":
    samples = [
        (
            "Bank Name: Airtel Bank \n"
            "Account Holder Name: Pradeep s Halyal \n"
            "IFSC Code:AIRP0000001\n"
            "Account number:6361718645\n"
            "\n"
            "UPI ID:6361718645-3@ybl\n"
            "Holder Name: Pradeep s Halyal"
        ),
        (
            "STATE BANK OF INDIA\n"
            "JADUMANI PANDA\n"
            "SBIN0064753\n"
            "40759947686"
        ),
    ]
    for sample in samples:
        print("---")
        for label, value in extract_payment_items(sample):
            print(f"{label or '(unlabeled)'}: {value!r}")

