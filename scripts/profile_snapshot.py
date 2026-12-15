"""Profile a PSC snapshot before building the pipeline (KAN-9).

Usage: python scripts/profile_snapshot.py [path-to-snapshot.txt.gz] > artifacts/data-profile.json

Read-only and standard library only. The numbers in artifacts/data-profile.md come from here.
The normalisation is a deliberately simple first version. The pipeline's own version (KAN-10)
is tested separately, and the two should agree.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
from collections import Counter, defaultdict

DEFAULT = "data/persons-with-significant-control-snapshot-2026-10-29-sample.txt.gz"
SNAPSHOT_DATE = "2026-10-29"
CORPORATE = "corporate-entity-person-with-significant-control"
UK_WORDS = (
    "england",
    "wales",
    "scotland",
    "northern ireland",
    "united kingdom",
    "uk",
    "great britain",
    "gb",
    "gbr",
    "britain",
    "companies house",
    "companies act",
    "registrar of companies",
)
BLANK = {"", "n/a", "na", "none", "unknown", "-", "not applicable"}


def norm_company_number(raw: str) -> str:
    s = raw.strip().upper()
    if s.isdigit():
        return s.zfill(8)
    m = re.fullmatch(r"([A-Z]{2})(\d{1,6})", s)
    return m[1] + m[2].zfill(6) if m else s


def shape(s: str) -> str:
    return re.sub(r"[a-z]", "a", re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", s)))


def jurisdiction(ident: dict) -> str:
    """'uk', 'foreign' or 'unknown', from the free-text registration fields."""
    fields = [
        str(ident.get(k) or "").strip().lower()
        for k in ("country_registered", "place_registered", "legal_authority")
    ]
    text = " ".join(fields)
    if any(re.search(rf"\b{re.escape(w)}\b", text) for w in UK_WORDS):
        return "uk"
    if fields[0] in BLANK and fields[1] in BLANK:
        return "unknown"
    return "foreign"


def is_current(d: dict) -> bool:
    return not d.get("ceased_on") and d.get("ceased") is not True


def main(path: str) -> dict:
    p: dict = {"input": path, "snapshot_date": SNAPSHOT_DATE}
    kinds, invalid, cn_shapes, dup_kinds, warnings = Counter(), [], Counter(), Counter(), Counter()
    seen: dict[str, dict] = {}
    records = []
    trailer = None
    lines = 0
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            lines += 1
            try:
                r = json.loads(line)
            except json.JSONDecodeError as e:
                invalid.append({"line": lineno, "length": len(line), "error": e.msg, "pos": e.pos})
                continue
            d = r.get("data") or {}
            if "company_number" not in r:
                trailer = d
                continue
            self_link = (d.get("links") or {}).get("self")
            if self_link in seen:
                dup_kinds[d.get("kind")] += 1
                # Same links.self = the same registration record repeated, not a repeated person.
                warnings[
                    "repeated_identical_record"
                    if seen[self_link] == r
                    else "repeated_conflicting_record"
                ] += 1
                continue
            seen[self_link] = r
            kinds[d.get("kind")] += 1
            cn_shapes[shape(r["company_number"])] += 1
            records.append(r)

    p["lines"] = lines
    p["invalid_json"] = invalid
    p["trailer"] = trailer
    p["unique_records_by_kind"] = dict(kinds.most_common())
    p["duplicates_dropped_by_kind"] = dict(dup_kinds.most_common())
    p["company_number_shapes"] = dict(cn_shapes.most_common())

    companies = {norm_company_number(r["company_number"]) for r in records}
    p["companies_raw"] = len({r["company_number"] for r in records})
    p["companies_normalised"] = len(companies)
    p["company_numbers_changed_by_normalisation"] = sum(
        1 for r in records if norm_company_number(r["company_number"]) != r["company_number"]
    )

    # Reconcile against the trailer's own totals. Truncated lines can't be classified,
    # so they are listed separately rather than assigned to a kind.
    psc_kinds = [
        k for k in kinds if k not in ("persons-with-significant-control-statement", "exemptions")
    ]
    p["reconciliation"] = {
        "trailer_psc_count": trailer and trailer.get("persons_of_significant_control_count"),
        "unique_psc_records": sum(kinds[k] for k in psc_kinds),
        "invalid_json_lines": len(invalid),
        "trailer_statements_count": trailer and trailer.get("statements_count"),
        "unique_statements": kinds["persons-with-significant-control-statement"],
        "trailer_exemptions_count": trailer and trailer.get("exemptions_count"),
        "unique_exemptions": kinds["exemptions"],
    }

    current, ceased = Counter(), Counter()
    for r in records:
        d = r["data"]
        (current if is_current(d) else ceased)[d["kind"]] += 1
        n, c = d.get("notified_on"), d.get("ceased_on")
        if c and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", c):
            warnings["ceased_on_datetime_format"] += 1
        if n and n > SNAPSHOT_DATE:
            warnings["notified_after_snapshot"] += 1
        if n and c and c[:10] < n:
            warnings["ceased_before_notified"] += 1
        if d["kind"] == "individual-person-with-significant-control" and is_current(d):
            if not d.get("date_of_birth"):
                warnings["current_individual_missing_dob"] += 1
            if not d.get("natures_of_control"):
                warnings["current_individual_missing_natures_of_control"] += 1
    p["current_by_kind"] = dict(current.most_common())
    p["ceased_by_kind"] = dict(ceased.most_common())

    # Corporate PSC edges: can each current one be followed to a company in the snapshot?
    resolution, reg_shapes, foreign_matches = Counter(), Counter(), []
    edges: dict[str, set[str]] = defaultdict(set)
    for r in records:
        d = r["data"]
        if d["kind"] != CORPORATE or not is_current(d):
            continue
        ident = d.get("identification") or {}
        rn = (ident.get("registration_number") or "").strip()
        reg_shapes[shape(rn) if rn else "<none>"] += 1
        child = norm_company_number(r["company_number"])
        if not rn:
            resolution["no_registration_number"] += 1
            continue
        parent = norm_company_number(rn)
        where = jurisdiction(ident)
        if parent in companies and where != "foreign":
            resolution["followable" if where == "uk" else "followable_on_number_only"] += 1
            edges[child].add(parent)
        elif parent in companies:
            resolution["foreign_number_collision"] += 1
            foreign_matches.append(
                {
                    "company": child,
                    "registration_number": rn,
                    "country_registered": ident.get("country_registered"),
                    "place_registered": ident.get("place_registered"),
                }
            )
        elif where == "foreign":
            resolution["foreign_registration"] += 1
        else:
            resolution["not_in_snapshot"] += 1
    p["current_corporate_psc_resolution"] = dict(resolution.most_common())
    p["registration_number_shapes_top"] = dict(reg_shapes.most_common(15))
    p["foreign_number_collision_examples"] = foreign_matches[:10]

    # Graph shape: breadth-first from every company, visiting each company once (spec rule).
    depth_hist, in_cycle = Counter(), set()
    self_loops = sorted(c for c, ps in edges.items() if c in ps)
    for start in edges:
        frontier, visited, depth = {start}, {start}, 0
        while frontier:
            nxt = set()
            for c in frontier:
                for parent in edges.get(c, ()):
                    if parent == start:
                        in_cycle.add(start)
                    elif parent not in visited:
                        visited.add(parent)
                        nxt.add(parent)
            frontier = nxt
            depth += 1 if nxt else 0
        depth_hist[depth] += 1
    p["graph"] = {
        "companies_with_followable_corporate_psc": len(edges),
        "max_levels_above_company_histogram": dict(sorted(depth_hist.items())),
        "companies_in_a_cycle": len(in_cycle),
        "self_owning_companies": len(self_loops),
    }

    # Person identity across companies: is there a usable ID?
    def notification_id(d: dict) -> str | None:
        return ((d.get("links") or {}).get("persons_with_significant_control") or {}).get(
            "notifications"
        )

    def low(x):
        return " ".join(str(x or "").lower().split())

    by_key, by_notif = defaultdict(set), defaultdict(set)
    middles = defaultdict(set)  # base identity -> middle names seen ("" = none)
    same_company = defaultdict(list)  # (company, person key) -> distinct current records
    for r in records:
        d = r["data"]
        if d["kind"] != "individual-person-with-significant-control" or not is_current(d):
            continue
        company = norm_company_number(r["company_number"])
        dob = d.get("date_of_birth") or {}
        # Identity (spec section 5): forename + surname + birth year/month, no title. Middle names
        # are compared separately below: a missing middle name matches a present one.
        el = d.get("name_elements") or {}
        if el.get("surname"):
            base = (low(el.get("forename")), low(el["surname"]), dob.get("year"), dob.get("month"))
            middle = low(el.get("middle_name"))
        else:
            base, middle = (low(d.get("name")), "", dob.get("year"), dob.get("month")), ""
        middles[base].add(middle)
        key = (base, middle)
        by_key[key].add(company)
        if dob.get("year"):  # spec: individuals without a birth date are never merged
            same_company[(company, key)].append(d)
        if nid := notification_id(d):
            by_notif[nid].add(company)

    # Compatible middle names: where a base identity has exactly one named middle name, records
    # without a middle name are the same person. With two or more different middle names it's
    # ambiguous which one a blank belongs to, so blanks stay separate (and are counted).
    def resolved(key):
        base, middle = key
        named = middles[base] - {""}
        return (base, next(iter(named))) if not middle and len(named) == 1 else key

    ambiguous = sum(1 for m in middles.values() if "" in m and len(m - {""}) > 1)
    merged_keys = defaultdict(set)
    for key, companies in by_key.items():
        merged_keys[resolved(key)] |= companies
    by_key = merged_keys
    merged_same = defaultdict(list)
    for (company, key), recs in same_company.items():
        merged_same[(company, resolved(key))] += recs
    same_company = merged_same

    # Same person with more than one current registration at one company.
    groups = [g for g in same_company.values() if len(g) > 1]
    ids = [[notification_id(d) for d in g] for g in groups]
    p["person_identity"] = {
        "name_dob_keys": len(by_key),
        "blank_middle_name_ambiguous": ambiguous,
        "name_dob_keys_at_more_than_one_company": sum(1 for v in by_key.values() if len(v) > 1),
        "notification_ids_at_more_than_one_company": sum(
            1 for v in by_notif.values() if len(v) > 1
        ),
        "same_person_multiple_registrations_at_one_company": {
            "groups": len(groups),
            "notification_id_same": sum(1 for i in ids if all(i) and len(set(i)) == 1),
            "notification_id_different": sum(1 for i in ids if all(i) and len(set(i)) > 1),
            "notification_id_missing_on_one": sum(1 for i in ids if not all(i)),
            "natures_of_control_differ": sum(
                1
                for g in groups
                if len({tuple(sorted(d.get("natures_of_control") or [])) for d in g}) > 1
            ),
        },
    }
    warnings["same_person_multiple_registrations"] = len(groups)
    p["warnings"] = dict(warnings.most_common())
    return p


if __name__ == "__main__":
    json.dump(
        main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT), sys.stdout, indent=2, default=str
    )
    print()
