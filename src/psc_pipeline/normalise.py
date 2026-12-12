"""Pure normalisation rules from artifacts/spec.md sections 1, 2 and 4. No I/O."""

from __future__ import annotations

import re
from dataclasses import dataclass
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


def _norm(s) -> str:
    return " ".join(str(s or "").lower().split())


@dataclass(frozen=True)
class Identity:
    """Who a person record is, for merging and de-duplicating persons (spec section 5).

    base is (forename, surname, birth year, birth month), with no title: the same person appears
    as "Mr X" and "X" (61 in the sample). Middle names are compared separately, because one
    record may leave the middle name out (see PersonIndex). base is None for records that can't
    be matched safely (super-secure, or no birth date): they are never merged with anyone.
    """

    base: tuple | None
    middle: str = ""


def identity(data: dict) -> Identity:
    """Works on raw record data and on classify's person dicts (same field names)."""
    dob = data.get("date_of_birth") or {}
    if data.get("kind") == SUPER_SECURE or not dob.get("year"):
        return Identity(None)
    el = data.get("name_elements") or {}
    if el.get("surname"):
        base = (_norm(el.get("forename")), _norm(el["surname"]), dob["year"], dob.get("month"))
        return Identity(base, _norm(el.get("middle_name")))
    name = _norm(data.get("name"))  # no name elements: fall back to the display name
    return Identity((name, "", dob["year"], dob.get("month"))) if name else Identity(None)


class PersonIndex:
    """Finds whether a person has been seen before, under the compatible-middle-name rule.

    Two records are the same person when their base identity matches and their middle names
    are compatible: equal, or missing on one side. "Georgia Pinoby" matches "Georgia Ferdinand
    Pinoby" (found by the KAN-14 hand trace), but "John Paul Smith" doesn't match "John Peter
    Smith". Once a blank middle name is matched to a named one, the entry takes the named one,
    so a later third variant can't join it.
    """

    def __init__(self) -> None:
        self._by_base: dict[tuple, list[list]] = {}

    def match_or_add(self, ident: Identity, value: object) -> object | None:
        """Return the value already stored for this person, or store value and return None."""
        if ident.base is None:
            return None
        entries = self._by_base.setdefault(ident.base, [])
        for entry in entries:  # entry = [middle name, value]
            if not entry[0] or not ident.middle or entry[0] == ident.middle:
                entry[0] = entry[0] or ident.middle
                return entry[1]
        entries.append([ident.middle, value])
        return None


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
