"""End to end: run the real CLI, as the CronJob would, on a small fixture snapshot.

The fixture is described line by line in tests/fixtures/README.md.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "mini-snapshot-2026-10-29.txt"
TEST_DB = os.environ.get("PSC_TEST_DATABASE_URL")


def run_cli(tmp_path, *extra, env_extra=None):
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "PSC_DRY_RUN")}
    env.update(env_extra or {})
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "psc_pipeline",
            "--input",
            str(FIXTURE),
            "--output-dir",
            str(tmp_path),
            *extra,
        ],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
    )


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    out = tmp_path_factory.mktemp("e2e")
    proc = run_cli(out)
    records = {
        r["company_number"]: r
        for r in map(json.loads, (out / "company_psc.jsonl").read_text().splitlines())
    }
    report = json.loads((out / "dq_report.json").read_text())
    quarantine = [json.loads(x) for x in (out / "quarantine.jsonl").read_text().splitlines()]
    return proc, records, report, quarantine


def levels(record):
    return {
        lv["level"]: {
            "persons": [p["name"] for p in lv["persons"]],
            "unresolved": [(u["name"], u["reason"]) for u in lv["unresolved"]],
        }
        for lv in record["levels"]
    }


def test_cli_succeeds_and_logs_a_summary(result):
    proc, *_ = result
    assert proc.returncode == 0, proc.stderr
    # A tiny fixture breaches the rate thresholds (1 of 14 lines quarantined, 1 of 4 corporate
    # PSCs unresolved): reported and logged as warnings, but the job still succeeds (KAN-13 scope).
    assert "data quality: attention" in proc.stderr
    assert "threshold breached (not failing the run)" in proc.stderr
    assert "wrote 6 company records" in proc.stderr


def test_one_record_per_company(result):
    _, records, *_ = result
    assert sorted(records) == [f"ZZ00000{i}" for i in range(1, 7)]


def test_task_md_example_with_dirty_numbers_and_an_unresolved_owner(result):
    _, records, *_ = result
    assert levels(records["ZZ000001"]) == {
        0: {"persons": ["Ada Example"], "unresolved": []},  # Old Owner (ceased) is excluded
        1: {"persons": ["Bo Example"], "unresolved": []},  # repeated Bo appears once
        2: {
            "persons": ["Cy Example"],
            "unresolved": [("Lux Holdings SARL", "foreign_registration")],
        },
    }
    cy = records["ZZ000001"]["levels"][2]["persons"][0]
    assert cy["path"] == ["ZZ000001", "ZZ000002", "ZZ000003"]


def test_cycle_is_flagged_and_still_answered(result):
    _, records, *_ = result
    assert levels(records["ZZ000004"]) == {1: {"persons": ["Dee Example"], "unresolved": []}}
    assert records["ZZ000004"]["cycle_detected"] is True
    assert records["ZZ000001"]["cycle_detected"] is False


def test_statement_only_company(result):
    _, records, *_ = result
    assert records["ZZ000006"]["levels"] == []
    assert records["ZZ000006"]["statements"][0]["statement"].startswith("no-individual")


def test_report_accounts_for_every_line(result):
    _, _, report, quarantine = result
    assert report["problems"] == ["quarantine_rate", "unresolved_corporate_rate"]
    assert report["input"]["lines_read"] == 14
    assert report["input"]["quarantined_by_reason"] == {"invalid_json": 1}
    assert report["input"]["dropped_by_reason"] == {"repeated_identical_record": 1}
    assert report["input"]["fixed_by_reason"] == {"company_number_normalised": 1}
    assert report["current_records"]["ceased_excluded_by_kind"] == {
        "individual-person-with-significant-control": 1
    }
    assert all(c["ok"] for c in report["reconciliation"])
    assert [(q["line"], q["reason"]) for q in quarantine] == [(9, "invalid_json")]


def test_env_vars_configure_the_cli_like_the_helm_chart(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "psc_pipeline"],
        capture_output=True,
        text=True,
        timeout=120,
        env={
            **os.environ,
            "INPUT_PATH": str(FIXTURE),
            "OUTPUT_DIR": str(tmp_path),
            "PSC_DRY_RUN": "true",
        },
    )
    assert proc.returncode == 0, proc.stderr
    assert (tmp_path / "company_psc.jsonl").exists()


def test_bad_input_fails_the_job(tmp_path):
    proc = run_cli(tmp_path, "--input", str(tmp_path / "missing.txt.gz"))
    assert proc.returncode == 1
    assert "pipeline failed" in proc.stderr


@pytest.mark.skipif(not TEST_DB, reason="set PSC_TEST_DATABASE_URL to run Postgres tests")
def test_cli_loads_postgres_and_one_lookup_answers(tmp_path):
    psycopg = pytest.importorskip("psycopg")
    proc = run_cli(tmp_path, env_extra={"DATABASE_URL": TEST_DB})
    assert proc.returncode == 0, proc.stderr
    with psycopg.connect(TEST_DB) as conn:
        (payload,) = conn.execute(
            "SELECT payload FROM company_psc WHERE company_number = %s", ("ZZ000001",)
        ).fetchone()
        conn.execute("DROP TABLE company_psc")
    assert [lv["level"] for lv in payload["levels"]] == [0, 1, 2]
