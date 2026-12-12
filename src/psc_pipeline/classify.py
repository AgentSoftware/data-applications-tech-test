"""Turn accepted records into one PSC summary per company (spec sections 2, 3 and 4).

Per company: persons (same-person registrations merged), non-person controllers, corporate
edges that can be followed, corporate PSCs that can't (with a reason), statements and
exemptions. Following the edges into levels is KAN-11 (resolve.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from psc_pipeline.ingest import Record
from psc_pipeline.normalise import (
    CORPORATE,
    EXEMPTIONS,
    NON_PERSON_CONTROLLER_KINDS,
    PERSON_KINDS,
    STATEMENT,
    SUPER_SECURE,
    PersonIndex,
    identity,
    is_current,
    jurisdiction,
    normalise_company_number,
)
from psc_pipeline.quality import Quality

PERSON_FIELDS = (
    "name",
    "name_elements",
    "date_of_birth",
    "nationality",
    "country_of_residence",
    "natures_of_control",
    "notified_on",
)


@dataclass
class Edge:
    parent: str  # normalised company number of the corporate PSC
    name: str
    natures_of_control: list[str]
    notified_on: str | None
    source: str  # links.self
    on_number_only: bool = False  # jurisdiction unknown, matched on number alone


@dataclass
class CompanyPSCs:
    company_number: str
    # first source record (links.self) -> person, with same-person registrations merged
    persons: dict[str, dict] = field(default_factory=dict)
    non_person_controllers: list[dict] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    unresolved: list[dict] = field(default_factory=list)
    statements: list[dict] = field(default_factory=list)
    exemptions: list[dict] = field(default_factory=list)
    _index: PersonIndex = field(default_factory=PersonIndex, repr=False, compare=False)


def classify(records: list[Record], snapshot_date: str, quality: Quality) -> dict[str, CompanyPSCs]:
    companies: dict[str, CompanyPSCs] = {}
    for rec in records:
        companies.setdefault(rec.company_number, CompanyPSCs(rec.company_number))
    known = set(companies)

    for rec in records:
        d, company = rec.data, companies[rec.company_number]
        kind = d["kind"]

        if kind != EXEMPTIONS and not is_current(d):
            quality.ceased_excluded[kind] += 1
            if d.get("notified_on") and d.get("ceased_on") and d["ceased_on"] < d["notified_on"]:
                quality.warnings["ceased_before_notified"] += 1
            continue

        quality.current[kind] += 1
        flags = []
        if d.get("notified_on") and d["notified_on"] > snapshot_date:
            quality.warnings["notified_after_snapshot"] += 1
            flags.append("notified_after_snapshot")

        if kind in PERSON_KINDS:
            _add_person(company, d, flags, quality)
        elif kind in NON_PERSON_CONTROLLER_KINDS:
            company.non_person_controllers.append(_controller(d, flags))
        elif kind == CORPORATE:
            _add_corporate(company, d, known, quality)
        elif kind == STATEMENT:
            company.statements.append(
                {"statement": d["statement"], "notified_on": d.get("notified_on")}
            )
        elif kind == EXEMPTIONS:
            company.exemptions.append({"exemptions": d["exemptions"]})

    return companies


def _add_person(company: CompanyPSCs, d: dict, flags: list[str], quality: Quality) -> None:
    kind = d["kind"]
    if kind == SUPER_SECURE:
        # Details withheld by Companies House: keep that it exists, not who it is.
        person = {"kind": kind, "name": None, "description": d.get("description")}
    else:
        person = {"kind": kind, **{f: d.get(f) for f in PERSON_FIELDS}}
        if not d.get("date_of_birth"):
            quality.warnings["person_missing_date_of_birth"] += 1
        if not d.get("natures_of_control"):
            quality.warnings["person_missing_natures_of_control"] += 1
    person["redacted"] = kind == SUPER_SECURE
    person["natures_of_control"] = list(d.get("natures_of_control") or [])
    person["notified_on"] = d.get("notified_on")
    person["source_records"] = [d["links"]["self"]]
    person["flags"] = list(flags)

    existing = company._index.match_or_add(identity(d), person)
    if existing is None:
        company.persons[d["links"]["self"]] = person
        return

    # Same person, another registration at the same company: merge, losing nothing (spec 5).
    if len(existing["source_records"]) == 1:
        quality.warnings["same_person_multiple_registrations"] += 1
    existing["source_records"] += person["source_records"]
    for nature in person["natures_of_control"]:
        if nature not in existing["natures_of_control"]:
            existing["natures_of_control"].append(nature)
    dates = [x for x in (existing["notified_on"], person["notified_on"]) if x]
    existing["notified_on"] = min(dates) if dates else None
    existing["flags"] = sorted(set(existing["flags"]) | set(person["flags"]))


def _controller(d: dict, flags: list[str]) -> dict:
    return {
        "kind": d["kind"],
        "name": d.get("name"),
        "natures_of_control": d.get("natures_of_control") or [],
        "notified_on": d.get("notified_on"),
        "source_records": [d["links"]["self"]],
        "flags": flags,
    }


def _add_corporate(company: CompanyPSCs, d: dict, known: set[str], quality: Quality) -> None:
    ident = d.get("identification") or {}
    raw_number = (ident.get("registration_number") or "").strip()
    where = jurisdiction(ident)
    parent = normalise_company_number(raw_number) if raw_number else None

    if not raw_number:
        reason = "no_registration_number"
    elif parent in known and where != "foreign":
        outcome = "followable" if where == "uk" else "followable_on_number_only"
        quality.corporate_edges[outcome] += 1
        company.edges.append(
            Edge(
                parent=parent,
                name=d.get("name"),
                natures_of_control=d.get("natures_of_control") or [],
                notified_on=d.get("notified_on"),
                source=d["links"]["self"],
                on_number_only=where != "uk",
            )
        )
        return
    elif parent in known:
        reason = "foreign_number_collision"
    elif where == "foreign":
        reason = "foreign_registration"
    else:
        reason = "not_in_snapshot"

    quality.corporate_edges[reason] += 1
    company.unresolved.append(
        {
            "name": d.get("name"),
            "registration_number": raw_number or None,
            "country_registered": ident.get("country_registered"),
            "reason": reason,
            "natures_of_control": d.get("natures_of_control") or [],
            "notified_on": d.get("notified_on"),
            "source_records": [d["links"]["self"]],
        }
    )
