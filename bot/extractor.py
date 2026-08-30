"""
UPI ID extraction logic.

WHY THIS APPROACH
------------------
A UPI Virtual Payment Address (VPA) looks exactly like an email address:
    <identifier>@<handle>

There is no fixed, public, complete list of valid UPI handles (banks/PSPs add
new ones regularly: ybl, oksbi, okaxis, okhdfcbank, ibl, axl, apl, ptsbi,
ptyes, jio, upi, axisbank, icici, kbl, cnrb, ... the list keeps growing).
So instead of whitelisting handles, we use a structural rule that is true in
practice for essentially all real-world data:

    - A UPI handle (the part after "@") is a short, plain alphabetic token
      with NO dot in it -> "ybl", "oksbi", "paytm", "icici"
    - An email domain ALWAYS has a dot because of the TLD requirement
      -> "gmail.com", "yahoo.co.in", "outlook.com"

So: if the text right after "@" contains a dot immediately followed by more
letters, we treat it as an email domain and reject it. Otherwise, we treat it
as a UPI handle and accept it.

This is a heuristic, not a UPI-registry lookup (no such public API/registry
exists for bots to query). It correctly handles every normal case described
in the requirements. Known, documented edge cases are listed in the README.

SAFETY (ReDoS)
--------------
All quantifiers below are bounded ({1,255}, {1,63}, {2,24} etc.) and the
character classes used do not overlap in a way that causes catastrophic
backtracking. Telegram itself caps message text at 4096 characters and
captions at 1024 characters, and we defensively re-truncate to
_MAX_INPUT_LENGTH before running the regex, so worst-case work is small and
bounded regardless of what a client sends.
"""

from __future__ import annotations

import re

# Telegram's own hard limit for message text. Captions are capped lower
# (1024), but truncating to the larger of the two is a safe, defensive bound.
_MAX_INPUT_LENGTH = 4096

# local part: starts with a letter/digit, then letters/digits/dot/hyphen/underscore
# domain part: starts with a letter, then letters/digits, optionally followed by
#              ".something" (which is what marks it as an EMAIL domain, not a UPI handle)
_UPI_CANDIDATE_RE = re.compile(
    r"(?<![\w.@-])"
    r"(?P<local>[A-Za-z0-9][A-Za-z0-9._-]{1,255})"
    r"@"
    r"(?P<domain>[A-Za-z][A-Za-z0-9]{1,63}(?:\.[A-Za-z]{2,24})?)"
    r"(?![\w@-])(?!\.[A-Za-z0-9])"
)


def extract_upi_ids(text: str | None) -> list[str]:
    """
    Extract unique, likely-valid UPI IDs from free-form text.

    - Distinguishes UPI IDs from email addresses (no dot in the handle).
    - Not restricted to a fixed handle whitelist.
    - Case-insensitive de-duplication (keeps the first-seen casing).
    - Ignores surrounding punctuation/text.
    - Safe against ReDoS (bounded quantifiers + truncated input).

    Returns a list of UPI IDs in the order they first appeared.
    """
    if not text:
        return []

    text = text[:_MAX_INPUT_LENGTH]

    seen: set[str] = set()
    results: list[str] = []

    for match in _UPI_CANDIDATE_RE.finditer(text):
        local = match.group("local")
        domain = match.group("domain")

        if "." in domain:
            # Looks like an email domain (has a TLD), e.g. gmail.com -> skip
            continue

        candidate = f"{local}@{domain}"
        key = candidate.lower()
        if key in seen:
            continue

        seen.add(key)
        results.append(candidate)

    return results


if __name__ == "__main__":
    # Quick manual sanity check: `python -m bot.extractor`
    samples = [
        "6205738629-2@ybl\n600\nName - ABC\nAcc no - XXXXX",
        "abc@gmail.com is my email, pay to 9876543210@paytm",
        "Send to 9876543210@ybl. Thanks!",
        "9876543210@icici and 9876543210@ICICI are the same",
        "no upi id here, just text@word without a proper handle... maybe",
        "multiple: 111222333@axl, 444555666@oksbi, contact me at test@yahoo.co.in",
    ]
    for s in samples:
        print(repr(s), "->", extract_upi_ids(s))
