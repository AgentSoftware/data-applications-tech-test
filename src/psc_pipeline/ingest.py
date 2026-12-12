"""Read the snapshot, validate each record and quarantine what can't be trusted (spec section 1).

The input file is only ever read. Every record that is dropped, fixed or quarantined is counted
in Quality, with a reason.
"""

from __future__ import annotations

import gzip
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from psc_pipeline.normalise import (
    EXEMPTIONS,
    KNOWN_KINDS,
    STATEMENT,
    SUPER_SECURE,
    TRAILER,
    normalise_company_number,
    normalise_date,
)
from psc_pipeline.quality import Quality

# Fields a record must have, beyond company_number, kind and links.self.
REQUIRED = {STATEMENT: ("statement",), EXEMPTIONS: ("exemptions",), SUPER_SECURE: ()}
DEFAULT_REQUIRED = ("name",)  # every other PSC kind

_CONFLICTED = object()  # marks a links.self that already had conflicting copies


@dataclass
class Record:
    line: int
    company_number: str  # normalised
    data: dict  # dates normalised to YYYY-MM-DD


@dataclass
class Ingested:
    records: list[Record] = field(default_factory=list)
    trailer: dict | None = None


def snapshot_date(trailer: dict | None, path: str | Path) -> str:
    """The snapshot's date: from the trailer's generated_at, else from the file name."""
    if trailer and trailer.get("generated_at"):
        return str(trailer["generated_at"])[:10]
    if m := re.search(r"\d{4}-\d{2}-\d{2}", Path(path).name):
        return m[0]
    raise ValueError(f"can't tell the snapshot date of {path}: no trailer and no date in name")


def read_lines(path: str | Path) -> Iterator[str]:
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as fh:
        yield from fh


def ingest(lines: Iterable[str], quality: Quality) -> Ingested:
    out = Ingested()
    seen: dict[str, object] = {}  # links.self -> parsed original, to spot repeated records
    index: dict[str, int] = {}  # links.self -> position in out.records

    for lineno, raw in enumerate(lines, 1):
        raw = raw.rstrip("\n")
        if not raw.strip():
            continue
        quality.records_read += 1

        try:
            obj = json.loads(raw)
        except json.JSONDecodeError as e:
            quality.quarantine_record("invalid_json", lineno, raw, f"{e.msg} (char {e.pos})")
            continue

        data = obj.get("data") if isinstance(obj, dict) else None
        if not isinstance(data, dict):
            quality.quarantine_record("missing_data", lineno, raw)
            continue

        kind = data.get("kind")
        if kind == TRAILER and "company_number" not in obj:
            out.trailer = data
            continue
        if kind not in KNOWN_KINDS:
            quality.quarantine_record("unknown_kind", lineno, raw, str(kind))
            continue

        # Repeats first, so a repeated record is never counted twice as fixed or quarantined.
        self_link = (data.get("links") or {}).get("self")
        if not self_link:
            quality.quarantine_record("missing_self_link", lineno, raw)
            continue
        if self_link in seen:
            earlier = seen[self_link]
            if earlier is not _CONFLICTED and earlier == json.loads(raw):
                quality.dropped["repeated_identical_record"] += 1
                continue
            # Same registration, different content: no copy can be trusted.
            quality.quarantine_record("repeated_conflicting_record", lineno, raw, self_link)
            if earlier is not _CONFLICTED and self_link in index:
                rec = out.records[index.pop(self_link)]
                quality.quarantine_record(
                    "repeated_conflicting_record", rec.line, json.dumps(earlier), self_link
                )
                quality.accepted[rec.data["kind"]] -= 1
                rec.data = None  # removed below; keeps the other indexes valid
            seen[self_link] = _CONFLICTED
            continue
        seen[self_link] = json.loads(raw)

        raw_number = obj.get("company_number")
        company = normalise_company_number(raw_number)
        if company is None:
            quality.quarantine_record("invalid_company_number", lineno, raw, repr(raw_number))
            continue
        # links.self is /company/<number>/...; it must agree with the record's company.
        parts = self_link.split("/")
        if len(parts) < 3 or normalise_company_number(parts[2]) != company:
            quality.quarantine_record("company_number_mismatch", lineno, raw, self_link)
            continue

        missing = [f for f in REQUIRED.get(kind, DEFAULT_REQUIRED) if not data.get(f)]
        if missing:
            quality.quarantine_record("missing_required_field", lineno, raw, ",".join(missing))
            continue

        dates, date_fixes, bad = {}, [], None
        for f in ("notified_on", "ceased_on"):
            try:
                dates[f], fixed = normalise_date(data.get(f))
            except ValueError:
                bad = f"{f}={data.get(f)!r}"
                break
            if fixed:
                date_fixes.append(f"{f}_datetime")
        if bad:
            quality.quarantine_record("invalid_date", lineno, raw, bad)
            continue

        # The record is accepted: only now count its fixes.
        if company != raw_number:
            quality.fixed["company_number_normalised"] += 1
        for fix in date_fixes:
            quality.fixed[fix] += 1
        for f, value in dates.items():
            if value is not None:
                data[f] = value

        quality.accepted[kind] += 1
        index[self_link] = len(out.records)
        out.records.append(Record(line=lineno, company_number=company, data=data))

    out.records = [r for r in out.records if r.data is not None]
    return out
