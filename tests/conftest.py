"""Builders for synthetic snapshot records, shaped like the real Companies House data."""

from __future__ import annotations

import itertools
import json

_ids = itertools.count(1)

SEGMENT = {
    "individual-person-with-significant-control": "individual",
    "individual-beneficial-owner": "individual-beneficial-owner",
    "super-secure-person-with-significant-control": "super-secure",
    "legal-person-person-with-significant-control": "legal-person",
    "corporate-entity-beneficial-owner": "corporate-entity-beneficial-owner",
    "corporate-entity-person-with-significant-control": "corporate-entity",
    "persons-with-significant-control-statement": "statements",
    "exemptions": "exemptions",
}


def record(company: str, kind: str, *, self_company: str | None = None, **data) -> dict:
    link_company = (self_company or company).strip().upper()
    segment = SEGMENT.get(kind, "x")
    self_link = f"/company/{link_company}/persons-with-significant-control/{segment}/id{next(_ids)}"
    base = {
        "kind": kind,
        "etag": f"etag{next(_ids)}",
        "links": {"self": self_link},
        "notified_on": "2020-01-01",
    }
    base.update(data)
    return {"company_number": company, "data": base}


def individual(
    company: str, name: str = "Ada Lovelace", year: int = 1980, month: int = 1, **data
) -> dict:
    dob = {"date_of_birth": {"year": year, "month": month}} if year else {}
    return record(
        company,
        "individual-person-with-significant-control",
        name=name,
        natures_of_control=data.pop(
            "natures_of_control", ["ownership-of-shares-75-to-100-percent"]
        ),
        **dob,
        **data,
    )


def corporate(
    company: str, reg: str | None, name: str = "Parent Ltd", country: str = "England", **data
) -> dict:
    ident = {
        "country_registered": country,
        "place_registered": data.pop("place", "Companies House"),
    }
    if reg is not None:
        ident["registration_number"] = reg
    return record(
        company,
        "corporate-entity-person-with-significant-control",
        name=name,
        identification=ident,
        natures_of_control=["ownership-of-shares-75-to-100-percent"],
        **data,
    )


def statement(company: str, text: str = "psc-exists-but-not-identified", **data) -> dict:
    return record(company, "persons-with-significant-control-statement", statement=text, **data)


def trailer(**counts) -> dict:
    return {
        "data": {
            "kind": "totals#persons-of-significant-control-snapshot",
            "generated_at": "2026-10-29T07:08:01Z",
            **counts,
        }
    }


def lines(*objs) -> list[str]:
    return [o if isinstance(o, str) else json.dumps(o) for o in objs]
