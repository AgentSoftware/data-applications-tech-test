"""Materialise the supplied PSC snapshot as one JSON document per company."""

import argparse
import gzip
import json
import os
import re
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

SNAPSHOT = Path(
    "data/persons-with-significant-control-snapshot-2026-10-29-sample.txt.gz"
)
PERSON = "individual-person-with-significant-control"
CORPORATE = "corporate-entity-person-with-significant-control"
BENEFICIAL = "individual-beneficial-owner"
CORPORATE_BENEFICIAL = "corporate-entity-beneficial-owner"
INDIVIDUAL_KINDS = {PERSON, BENEFICIAL}
CORPORATE_KINDS = {CORPORATE, CORPORATE_BENEFICIAL}
STATEMENT = "persons-with-significant-control-statement"
# Companies House uses "signficant" in the sample, including for partnerships.
NO_CONTROLLER_STATEMENTS = {
    f"no-individual-or-entity-with-{word}-control{suffix}"
    for word in ("signficant", "significant")
    for suffix in ("", "-partnership")
}
INFORMATIONAL_STATEMENTS = {
    "all-beneficial-owners-identified",
    "nobody-has-become-or-ceased-to-be-a-beneficial-owner",
    "somebody-has-become-or-ceased-to-be-a-beneficial-owner",
}
TOTALS = "totals#persons-of-significant-control-snapshot"
UK_COUNTRY_LABELS = {
    "england",
    "wales",
    "england and wales",
    "england wales",
    "england/wales",
    "scotland",
    "northern ireland",
    "uk",
    "u.k.",
    "u.k",
    "gb-eng",
    "gb-nir",
    "uk-nir",
    "united kingdom",
    "gbr",
    "great britain",
    "united kingdom (england and wales)",
    "united kingdom - england and wales",
    "united kingdom (scotland)",
    "scotland united kingdom",
    "scotland, uk",
}


@dataclass
class Company:
    people: dict[str, tuple[str, str]] = field(default_factory=dict)
    owners: set[str] = field(default_factory=set)
    gaps: set[str] = field(default_factory=set)
    declared_none: bool = False


def number(raw):
    if not isinstance(raw, str):
        return None
    value = raw.strip().upper()
    if re.fullmatch("[0-9]{1,8}", value):
        return value.zfill(8)
    if re.fullmatch("[A-Z]{1,2}[0-9]{6,7}", value) and len(value) == 8:
        return value
    return None


def controller_number(raw):
    """Only expand short prefixes verified for the supplied corporate filings."""
    if isinstance(raw, str):
        match = re.fullmatch(r"(SC|SL|NI|ZC)([0-9]{1,5})", raw.strip().upper())
        if match and int(match[2]) > 0:
            return match[1] + match[2].zfill(6)
    return number(raw)


def damaged_company(raw):
    """Recover only a warning target from matching, unambiguous identifiers."""
    text = raw.decode("utf-8", errors="replace")
    ids = re.findall(r'"company_number"\s*:\s*"([^"]*)"', text)
    links = re.findall(r'"self"\s*:\s*"([^"]*)"', text)
    if len(ids) != 1 or len(links) != 1:
        return None
    company = number(ids[0])
    if company and links[0].startswith(f"/company/{company}/"):
        return company
    return None


def read_snapshot(path, stats):
    records = {}
    totals = None
    counts = Counter()
    affected = set()
    with gzip.open(path, "rb") as source:
        for line, raw in enumerate(source, 1):
            stats["lines"] += 1
            if totals is not None:
                raise ValueError("Data after totals")
            try:
                row = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError) as error:
                stats["malformed"] += 1
                company = damaged_company(raw)
                if company:
                    affected.add(company)
                else:
                    stats["malformed_unassigned"] += 1
                print(
                    json.dumps(
                        {
                            "line": line,
                            "error": type(error).__name__,
                            "reason": error.msg
                            if isinstance(error, json.JSONDecodeError)
                            else error.reason,
                            "company_number": company,
                        }
                    )
                )
                continue
            data = row["data"]
            kind = data["kind"]
            if kind == TOTALS:
                totals = data
                continue
            company = number(row["company_number"])
            link = data["links"]["self"]
            if not company or not link.startswith(f"/company/{company}/"):
                raise ValueError(f"Invalid company or inconsistent link on line {line}")
            if company != row["company_number"]:
                stats["fixed_company"] += 1
            if link in records:
                if records[link] != (company, data):
                    raise ValueError(f"Conflicting registration on line {line}")
                stats["duplicates"] += 1
                continue
            records[link] = (company, data)
            counts[kind] += 1

    if not totals or not records:
        raise ValueError("Missing totals or empty snapshot")
    expected = (
        totals["persons_of_significant_control_count"],
        totals["statements_count"],
        totals["exemptions_count"],
    )
    stats["source_records"] = sum(expected)
    actual = (
        len(records) - counts[STATEMENT] - counts["exemptions"],
        counts[STATEMENT],
        counts["exemptions"],
    )
    print(
        json.dumps(
            {"expected_psc_statement_exemption": expected, "unique_valid": actual}
        )
    )
    if (
        any(a > e for a, e in zip(actual, expected))
        or sum(expected) - len(records) != stats["malformed"]
    ):
        raise ValueError("Unreconciled totals")
    return date.fromisoformat(totals["generated_at"][:10]), records, affected


def parse_date(value, stats):
    if value.endswith("T00:00:00Z"):
        stats["fixed_timestamp"] += 1
        value = value[:10]
    return date.fromisoformat(value)


def uk_registration(identity, kind):
    # Only match whole labels. A similar spelling can belong to another register.
    raw = str(identity.get("country_registered") or "").casefold()
    country = " ".join(raw.replace("&", " and ").split())
    if country or kind != CORPORATE_BENEFICIAL:
        return country in UK_COUNTRY_LABELS
    # Overseas filings often give only the register. Match whole names so
    # "Companies House Gibraltar" cannot be mistaken for the UK register.
    register = str(identity.get("place_registered") or "").casefold()
    register = " ".join(re.sub(r"[,()-]", " ", register).replace("&", " and ").split())
    return register in {
        "companies house",
        "companies house uk",
        "uk companies house",
        "companies house england",
        "companies house england and wales",
        "the registrar of companies england and wales companies house",
        "registrar of companies united kingdom",
    }


def classify(node, data, link, as_of, stats):
    kind = data["kind"]
    if kind == "exemptions":
        return kind
    if data.get("ceased") is True:
        return "ceased"
    try:
        if "ceased_on" in data:
            end = parse_date(data["ceased_on"], stats)
            if end <= as_of:
                if "notified_on" in data and end < parse_date(
                    data["notified_on"], stats
                ):
                    stats["ceased_before_notification"] += 1
                return "ceased"
        if "notified_on" in data and parse_date(data["notified_on"], stats) > as_of:
            return "future"
    except (AttributeError, ValueError, TypeError):
        return "invalid_date"
    if kind == STATEMENT:
        if "notified_on" not in data:
            return "missing_notification"
        statement = data.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            return "invalid_statement"
        if statement in NO_CONTROLLER_STATEMENTS:
            node.declared_none = True
        elif statement not in INFORMATIONAL_STATEMENTS:
            # Keep unresolved statement codes, including new ones, visible.
            return "statement:" + statement
        return STATEMENT
    if kind not in INDIVIDUAL_KINDS and kind not in CORPORATE_KINDS:
        return "excluded_" + kind
    if "notified_on" not in data:
        return "missing_notification"
    if kind in INDIVIDUAL_KINDS:
        name = data.get("name")
        if (
            not isinstance(name, str)
            or not any(c.isalpha() for c in name)
            or "\x00" in name
        ):
            return "invalid_name"
        node.people[link] = (name.strip(), kind)
        stats[kind] += 1
        return "person"
    identity = data.get("identification") or {}
    raw = identity.get("registration_number")
    owner = controller_number(raw)
    if not owner:
        return "missing_or_invalid_registration"
    if not uk_registration(identity, kind):
        return "foreign_or_uncertain_register"
    if owner != raw:
        stats["fixed_registration"] += 1
        if owner[:2].isalpha() and len(raw.strip()) < 8:
            stats["padded_prefixed_registration"] += 1
    node.owners.add(owner)
    return "corporate"


def build_graph(records, as_of, stats, affected=()):
    graph = defaultdict(Company)
    for company in affected:
        graph[company].gaps.add("malformed_source_record")
    for link, (company, data) in records.items():
        node = graph[company]
        reason = classify(node, data, link, as_of, stats)
        stats[reason] += 1
        if reason not in {
            "person",
            "corporate",
            "ceased",
            "future",
            STATEMENT,
            "exemptions",
        }:
            node.gaps.add(reason)
    for node in graph.values():
        if node.declared_none and (node.people or node.owners or node.gaps):
            node.gaps.add("conflicting_no_controller_statement")
            stats["conflicting_no_controller_statement"] += 1
        if not (node.people or node.owners or node.gaps or node.declared_none):
            node.gaps.add("no_current_controller_information")
            stats["no_current_controller_information"] += 1
        missing = {key for key in node.owners if key not in graph}
        if missing:
            stats["missing_target"] += len(missing)
            node.gaps.add("missing_target")
            node.owners -= missing
    if not stats["person"]:
        raise ValueError("No current people found")
    flag_unresolved_chains(graph)
    return graph


def flag_unresolved_chains(graph):
    """Find closed ownership loops before combining results from other branches."""
    children = defaultdict(list)
    explained = set()
    for company, node in graph.items():
        for owner in node.owners:
            children[owner].append(company)
        if node.people or node.declared_none or node.gaps:
            explained.add(company)

    # Walk backwards from known outcomes, including explicit warnings. The
    # remaining companies can only reach loops without an outcome of their own.
    pending = list(explained)
    while pending:
        for child in children[pending.pop()]:
            if child not in explained:
                explained.add(child)
                pending.append(child)
    for company in graph.keys() - explained:
        graph[company].gaps.add("unresolved_ownership_chain")


def lookup(graph, root, as_of, stats):
    levels = defaultdict(dict)
    gaps = set()
    queue = deque([(root, {root})])
    while queue:
        company, path = queue.popleft()
        level = len(path) - 1
        node = graph[company]
        gaps.update(node.gaps)
        # Deduplicate results at each level, but keep exploring each route.
        # Different routes to the same company can have different valid next steps.
        for ref, (name, kind) in node.people.items():
            levels[level][ref] = {
                "name": name,
                "type": kind,
                "registration": ref,
                "registered_company_number": company,
            }
        for owner in node.owners:
            if owner in path:
                stats["cycle_edges_skipped"] += 1
                continue
            queue.append((owner, path | {owner}))
    return {
        "company_number": root,
        "as_of": as_of.isoformat(),
        "is_complete": not gaps,
        "declared_no_controllers": graph[root].declared_none and not gaps,
        "levels": {
            str(level): [people[ref] for ref in sorted(people)]
            for level, people in levels.items()
        },
        "warnings": sorted(gaps),
    }


def check_damage(stats, source, as_of):
    max_count = int(os.getenv("PSC_MAX_MALFORMED", "100"))
    max_percent = Decimal(os.getenv("PSC_MAX_MALFORMED_PERCENT", "0.1"))
    if max_count < 0 or not max_percent.is_finite() or not 0 <= max_percent <= 100:
        raise ValueError("Invalid malformed record limits")
    # Reconciled business records, excluding the footer and duplicate lines.
    total = stats["source_records"]
    damaged = stats["malformed"]
    if not damaged:
        return
    blocked = damaged > max_count or damaged * 100 > total * max_percent
    print(
        json.dumps(
            {
                "event": "psc_source_damage",
                "severity": "ERROR" if blocked else "WARNING",
                "source": source.name,
                "as_of": as_of.isoformat(),
                "malformed": damaged,
                "total": total,
                "max_count": max_count,
                "max_percent": str(max_percent),
                "publication_blocked": blocked,
            }
        )
    )
    if blocked:
        raise ValueError("Source damage exceeds configured limits")


@dataclass
class RunReport:
    counts: Counter = field(default_factory=Counter)
    snapshot_date: date | None = None
    stage: str = "read"


def run(path, report=None):
    if report is None:
        report = RunReport()
    stats = report.counts
    as_of, records, affected = read_snapshot(path, stats)
    report.snapshot_date = as_of
    report.stage = "compute"
    graph = build_graph(records, as_of, stats, affected)
    del records
    docs = {key: lookup(graph, key, as_of, stats) for key in graph}
    stats["companies"] = len(docs)
    stats["with_warnings"] = sum(bool(d["warnings"]) for d in docs.values())
    stats["without_people"] = sum(not d["levels"] for d in docs.values())
    print(json.dumps(stats, sort_keys=True))
    check_damage(stats, Path(path), as_of)
    return docs


def publish(db, path):
    """Use an autocommit connection so failed attempts survive rollback."""
    from psycopg.types.json import Jsonb

    db.execute("""
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            run_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            finished_at timestamptz,
            snapshot_date date,
            status text NOT NULL CHECK (status IN ('running', 'published', 'failed')),
            counts jsonb NOT NULL DEFAULT '{}',
            published_rows integer NOT NULL DEFAULT 0,
            failure text
        )
    """)
    run_id = db.execute(
        "INSERT INTO pipeline_runs (status) VALUES ('running') RETURNING run_id"
    ).fetchone()[0]
    print(json.dumps({"run_id": run_id, "status": "running"}))
    report = RunReport()
    try:
        docs = run(path, report)
        as_of = report.snapshot_date
        report.stage = "publish"
        with db.transaction():
            db.execute(
                "CREATE TABLE IF NOT EXISTS psc (company_number text PRIMARY KEY, response jsonb NOT NULL)"
            )
            db.execute("LOCK TABLE psc IN SHARE ROW EXCLUSIVE MODE")
            # Recheck after waiting for other writers. Older installs have no run history.
            latest = db.execute("""
                SELECT COALESCE(
                    (SELECT max(snapshot_date) FROM pipeline_runs WHERE status = 'published'),
                    (SELECT max((response->>'as_of')::date) FROM psc)
                )
            """).fetchone()[0]
            if latest and as_of < latest:
                report.stage = "older_snapshot"
                raise ValueError(f"Snapshot {as_of} is older than published {latest}")
            db.execute("DELETE FROM psc")
            with db.cursor().copy(
                "COPY psc (company_number, response) FROM STDIN"
            ) as copy:
                for company, response in docs.items():
                    copy.write_row((company, Jsonb(response)))
            db.execute(
                """
                UPDATE pipeline_runs SET status = 'published', finished_at = clock_timestamp(),
                    snapshot_date = %s, counts = %s, published_rows = %s WHERE run_id = %s
            """,
                (as_of, Jsonb(report.counts), len(docs), run_id),
            )
    except Exception as error:
        # Exception messages can include the rejected row or personal data.
        db.execute(
            """
            UPDATE pipeline_runs SET status = 'failed', finished_at = clock_timestamp(),
                snapshot_date = %s, counts = %s, failure = %s
            WHERE run_id = %s AND status = 'running'
        """,
            (
                report.snapshot_date,
                Jsonb(report.counts),
                f"{report.stage}: {type(error).__name__}",
                run_id,
            ),
        )
        raise
    print(json.dumps({"run_id": run_id, "published": len(docs)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=SNAPSHOT)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate and compute without writing to Postgres",
    )
    args = parser.parse_args()
    if args.check:
        run(args.input)
    else:
        import psycopg

        with psycopg.connect(connect_timeout=10, autocommit=True) as db:
            publish(db, args.input)
