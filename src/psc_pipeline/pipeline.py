"""Run the whole pipeline: ingest -> classify -> resolve -> write (-> load)."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from psc_pipeline.classify import classify
from psc_pipeline.ingest import ingest, read_lines, snapshot_date
from psc_pipeline.output import load_postgres, write_jsonl
from psc_pipeline.quality import Quality
from psc_pipeline.resolve import resolve_all

log = logging.getLogger(__name__)

OUTPUT_FILE = "company_psc.jsonl"


@dataclass
class RunResult:
    snapshot_date: str
    records_written: int
    rows_loaded: int | None
    output_file: Path
    quality: Quality


def run(
    input_path: str | Path,
    output_dir: str | Path,
    database_url: str | None = None,
    dry_run: bool = False,
) -> RunResult:
    started = time.monotonic()
    input_path, output_dir = Path(input_path), Path(output_dir)
    quality = Quality()

    ingested = ingest(read_lines(input_path), quality)
    snap = snapshot_date(ingested.trailer, input_path)
    log.info(
        "ingested %d records from %s (snapshot %s): quarantined %s, dropped %s",
        len(ingested.records),
        input_path,
        snap,
        dict(quality.quarantined),
        dict(quality.dropped),
    )

    companies = classify(ingested.records, snap, quality)
    out_file = output_dir / OUTPUT_FILE
    written = write_jsonl(resolve_all(companies, snap, quality), out_file)
    log.info("wrote %d company records to %s", written, out_file)

    rows = None
    if database_url and not dry_run:
        rows = load_postgres(out_file, database_url, snap)
    elif database_url:
        log.info("dry run: not loading into the database")
    else:
        log.info("no database URL: wrote files only")

    log.info("finished in %.1fs", time.monotonic() - started)
    return RunResult(snap, written, rows, out_file, quality)
