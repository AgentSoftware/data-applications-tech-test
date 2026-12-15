"""The data quality report for a run (spec section 7).

Says what was read, dropped, fixed, quarantined, excluded and couldn't be followed; reconciles
the counts against the snapshot's own trailer totals; and checks thresholds. In this version a
breached threshold is reported (status "attention", logged as a warning) but does not fail the
run: an agreed scope cut (KAN-13). Failing on breaches is the obvious next step.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from psc_pipeline.normalise import EXEMPTIONS, STATEMENT
from psc_pipeline.quality import Quality

log = logging.getLogger(__name__)

REPORT_FILE = "dq_report.json"
QUARANTINE_FILE = "quarantine.jsonl"

# Threshold -> limit. Chosen from the sample, with headroom; review them against real weeks.
THRESHOLDS = {
    "quarantine_rate_max": 0.001,  # sample: 3 / 48,154 = 0.006%
    "unresolved_corporate_rate_max": 0.15,  # sample: 746 / 8,637 = 8.6%
    "conflicting_repeats_max": 0,  # sample: 0
    "truncated_responses_max": 0,  # sample: 0
}


def _reconcile(name: str, expected: int | None, accepted: int, unexplained_allowance: int) -> dict:
    """A trailer total reconciles if the accepted records plus what was quarantined covers it.

    Quarantined lines that couldn't be parsed have no kind, so they may account for the gap in
    any total, but never for more than there were.
    """
    if expected is None:
        return {"check": name, "ok": None, "detail": "no trailer total to check against"}
    gap = expected - accepted
    ok = 0 <= gap <= unexplained_allowance
    return {
        "check": name,
        "ok": ok,
        "trailer": expected,
        "accepted": accepted,
        "gap": gap,
        "gap_explained_by_quarantine": min(max(gap, 0), unexplained_allowance),
    }


def build_report(
    quality: Quality,
    *,
    input_path: str,
    snapshot_date: str,
    trailer: dict | None,
    records_written: int,
    rows_loaded: int | None,
    dry_run: bool,
    duration_s: float,
) -> dict:
    q = quality
    quarantined = sum(q.quarantined.values())
    accepted_psc = sum(n for k, n in q.accepted.items() if k not in (STATEMENT, EXEMPTIONS))
    t = trailer or {}
    reconciliation = [
        _reconcile(
            "psc_count", t.get("persons_of_significant_control_count"), accepted_psc, quarantined
        ),
        _reconcile(
            "statements_count", t.get("statements_count"), q.accepted[STATEMENT], quarantined
        ),
        _reconcile(
            "exemptions_count", t.get("exemptions_count"), q.accepted[EXEMPTIONS], quarantined
        ),
    ]
    if trailer is None:
        reconciliation.append(
            {"check": "trailer_present", "ok": False, "detail": "no trailer record"}
        )

    current_corporate = sum(q.corporate_edges.values())
    unresolved = sum(n for k, n in q.corporate_edges.items() if not k.startswith("followable"))
    measures = {
        "quarantine_rate": quarantined / q.records_read if q.records_read else 0.0,
        "unresolved_corporate_rate": unresolved / current_corporate if current_corporate else 0.0,
        "conflicting_repeats": q.quarantined["repeated_conflicting_record"],
        "truncated_responses": q.resolution["responses_truncated"],
    }
    thresholds = [
        {
            "check": name,
            "value": round(value, 6) if isinstance(value, float) else value,
            "limit": THRESHOLDS[f"{name}_max"],
            "breached": value > THRESHOLDS[f"{name}_max"],
        }
        for name, value in measures.items()
    ]
    problems = [c["check"] for c in reconciliation if c["ok"] is False] + [
        c["check"] for c in thresholds if c["breached"]
    ]

    return {
        "status": "attention" if problems else "ok",
        "problems": problems,
        "run": {
            "input": input_path,
            "snapshot_date": snapshot_date,
            "dry_run": dry_run,
            "duration_s": round(duration_s, 2),
            "records_written": records_written,
            "rows_loaded": rows_loaded,
        },
        "input": {
            "lines_read": q.records_read,
            "accepted": sum(q.accepted.values()),
            "accepted_by_kind": dict(q.accepted.most_common()),
            "quarantined": quarantined,
            "quarantined_by_reason": dict(q.quarantined.most_common()),
            "dropped_by_reason": dict(q.dropped.most_common()),
            "fixed_by_reason": dict(q.fixed.most_common()),
        },
        "reconciliation": reconciliation,
        "current_records": {
            "current_by_kind": dict(q.current.most_common()),
            "ceased_excluded_by_kind": dict(q.ceased_excluded.most_common()),
        },
        "corporate_pscs": {
            "current": current_corporate,
            "outcomes": dict(q.corporate_edges.most_common()),
            "unresolved": unresolved,
        },
        "ownership_chains": {**dict(q.resolution), "max_depth": q.max_depth},
        "warnings": dict(q.warnings.most_common()),
        "thresholds": thresholds,
    }


def write_report(report: dict, quality: Quality, output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / REPORT_FILE
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    quarantine_path = output_dir / QUARANTINE_FILE
    with quarantine_path.open("w", encoding="utf-8") as fh:
        for item in quality.quarantine:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    return report_path, quarantine_path


def log_summary(report: dict) -> None:
    i, c = report["input"], report["corporate_pscs"]
    log.info(
        "data quality: %s | read %d, accepted %d, quarantined %d %s, dropped %s, fixed %s",
        report["status"],
        i["lines_read"],
        i["accepted"],
        i["quarantined"],
        i["quarantined_by_reason"],
        i["dropped_by_reason"],
        i["fixed_by_reason"],
    )
    log.info(
        "corporate PSCs: %d current, %d can't be followed %s | "
        "chains: max depth %d, %d responses touch a cycle",
        c["current"],
        c["unresolved"],
        {k: v for k, v in c["outcomes"].items() if not k.startswith("followable")},
        report["ownership_chains"]["max_depth"],
        report["ownership_chains"].get("responses_with_cycle", 0),
    )
    for check in report["reconciliation"]:
        if check["ok"] is False:
            log.warning("trailer reconciliation failed: %s", check)
    for check in report["thresholds"]:
        if check["breached"]:
            log.warning("threshold breached (not failing the run): %s", check)
