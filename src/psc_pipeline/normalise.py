"""Pure normalisation rules from artifacts/spec.md sections 1, 2 and 4. No I/O."""

from __future__ import annotations

import re
from datetime import date

# Valid after normalisation: 8 digits, 2 letters + 6 digits (SC, OC, NI…), or 1 letter + 7 digits
# (old Northern Ireland numbers such as R0000134).
COMPANY_NUMBER = re.compile(r"\d{8}|[A-Z]{2}\d{6}|[A-Z]\d{7}")

UK_TERMS = (
    "england",
    "wales",
    "scotland",
    "northern ireland",
    "united kingdom",
    "uk",
    "great britain",
    "britain",
    "gb",
    "gbr",
    "companies house",
    "companies act",
    "registrar of companies",
)
_UK = re.compile(r"\b(" + "|".join(re.escape(t) for t in UK_TERMS) + r")\b")
BLANK = {"", "n/a", "na", "none", "unknown", "-", "not applicable"}


def normalise_company_number(raw: str | None) -> str | None:
    """Trim and uppercase, then zero-pad digits to 8 or a 2-letter prefix's digits to 6.

    Returns None when the result still isn't a valid company number.
    """
    if raw is None:
        return None
    s = str(raw).strip().upper()
    if s.isdigit():
        s = s.zfill(8)
    elif m := re.fullmatch(r"([A-Z]{2})(\d{1,6})", s):
        s = m[1] + m[2].zfill(6)
    return s if COMPANY_NUMBER.fullmatch(s) else None


def normalise_date(raw: str | None) -> tuple[str | None, bool]:
    """Return (YYYY-MM-DD or None, was_fixed). Datetimes are truncated to the date.

    Raises ValueError if the value isn't a date at all.
    """
    if raw is None or raw == "":
        return None, False
    s = str(raw).strip()
    fixed = False
    if len(s) > 10 and s[10] in "T ":
        s, fixed = s[:10], True
    date.fromisoformat(s)  # validates; raises ValueError
    return s, fixed


def jurisdiction(identification: dict | None) -> str:
    """'uk', 'foreign' or 'unknown', from free-text registration fields (spec section 4)."""
    ident = identification or {}
    fields = [
        str(ident.get(k) or "").strip().lower()
        for k in ("country_registered", "place_registered", "legal_authority")
    ]
    if _UK.search(" ".join(fields)):
        return "uk"
    if fields[0] in BLANK and fields[1] in BLANK:
        return "unknown"
    return "foreign"


def is_current(data: dict) -> bool:
    """Spec section 2: current means no ceased_on and ceased isn't true."""
    return not data.get("ceased_on") and data.get("ceased") is not True


def display_name_key(data: dict) -> str:
    elements = data.get("name_elements") or {}
    parts = [elements.get(k) for k in ("forename", "middle_name", "surname")]
    name = " ".join(str(p) for p in parts if p) if elements.get("surname") else data.get("name")
    return " ".join(str(name or "").lower().split())


def person_key(data: dict) -> tuple:
    """Identity for merging and deduplicating persons (spec section 5).

    Name without title (forename, middle name, surname from name_elements; the display name
    only if those are missing), lowercased and whitespace collapsed, + birth year and month.
    Titles are left out because the same person appears as "Mr X" and "X" (61 in the sample).
    Records that can't be matched safely (super-secure, or no birth date) are keyed by their
    own links.self, so they are never merged with anyone.
    """
    dob = data.get("date_of_birth") or {}
    name = display_name_key(data)
    if name and dob.get("year") and data.get("kind") != SUPER_SECURE:
        return ("person", name, dob.get("year"), dob.get("month"))
    return ("record", (data.get("links") or {}).get("self"))


# Record kinds (spec section 3).
INDIVIDUAL = "individual-person-with-significant-control"
INDIVIDUAL_BO = "individual-beneficial-owner"
SUPER_SECURE = "super-secure-person-with-significant-control"
LEGAL_PERSON = "legal-person-person-with-significant-control"
CORPORATE_BO = "corporate-entity-beneficial-owner"
CORPORATE = "corporate-entity-person-with-significant-control"
STATEMENT = "persons-with-significant-control-statement"
EXEMPTIONS = "exemptions"
TRAILER = "totals#persons-of-significant-control-snapshot"

PERSON_KINDS = {INDIVIDUAL, INDIVIDUAL_BO, SUPER_SECURE}
NON_PERSON_CONTROLLER_KINDS = {LEGAL_PERSON, CORPORATE_BO}
KNOWN_KINDS = PERSON_KINDS | NON_PERSON_CONTROLLER_KINDS | {CORPORATE, STATEMENT, EXEMPTIONS}
