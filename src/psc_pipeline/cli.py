"""Command-line entry point.

Every option can also be set by an environment variable, so the same image
runs locally and under the Helm chart's CronJob without changing the command.
"""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Sequence

from psc_pipeline.pipeline import run

DEFAULT_INPUT = "data/persons-with-significant-control-snapshot-2026-10-29-sample.txt.gz"
DEFAULT_OUTPUT_DIR = "output"

log = logging.getLogger("psc_pipeline")


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="psc_pipeline",
        description=(
            "Build a per-company dataset of current persons with significant control, "
            "grouped by control level, from a Companies House PSC snapshot."
        ),
    )
    parser.add_argument(
        "--input",
        default=os.environ.get("INPUT_PATH", DEFAULT_INPUT),
        help="Path to the snapshot (gzip JSON lines). Env: INPUT_PATH.",
    )
    parser.add_argument(
        "--output-dir",
        default=os.environ.get("OUTPUT_DIR", DEFAULT_OUTPUT_DIR),
        help="Directory for the JSONL output, quarantine and data quality report. Env: OUTPUT_DIR.",
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="PostgreSQL URL to load the output into. Omit to write files only. Env: DATABASE_URL.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=_env_flag("PSC_DRY_RUN"),
        help="Run the checks and report, but don't write to the database. Env: PSC_DRY_RUN.",
    )
    parser.add_argument(
        "--log-level",
        default=os.environ.get("LOG_LEVEL", "INFO"),
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Env: LOG_LEVEL.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(asctime)s %(levelname)s %(message)s")
    log.info("input=%s output_dir=%s dry_run=%s", args.input, args.output_dir, args.dry_run)
    try:
        run(args.input, args.output_dir, args.database_url, args.dry_run)
    except Exception:
        # Log the full traceback and fail the job, so the CronJob records a failed run.
        log.exception("pipeline failed")
        return 1
    return 0
