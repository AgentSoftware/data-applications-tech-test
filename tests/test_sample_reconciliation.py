"""Cross-check ingest + classify on the real sample against the independent profiling script.

scripts/profile_snapshot.py and the pipeline were written separately, so agreement between them
is evidence that both are right. If you change a rule on purpose, regenerate
artifacts/data-profile.json and the counts here move with it.
"""

import json
from pathlib import Path

import pytest

from psc_pipeline.classify import classify
from psc_pipeline.ingest import ingest, read_lines, snapshot_date
from psc_pipeline.normalise import EXEMPTIONS, STATEMENT
from psc_pipeline.quality import Quality

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "data/persons-with-significant-control-snapshot-2026-10-29-sample.txt.gz"
PROFILE = ROOT / "artifacts/data-profile.json"

pytestmark = pytest.mark.skipif(not SAMPLE.exists(), reason="sample snapshot not present")


@pytest.fixture(scope="module")
def run():
    q = Quality()
    out = ingest(read_lines(SAMPLE), q)
    companies = classify(out.records, snapshot_date(out.trailer, SAMPLE), q)
    return out, companies, q, json.loads(PROFILE.read_text())


def test_reconciles_with_the_snapshot_trailer(run):
    out, _, q, _ = run
    psc_records = [r for r in out.records if r.data["kind"] not in (STATEMENT, EXEMPTIONS)]
    statements = [r for r in out.records if r.data["kind"] == STATEMENT]
    # Every PSC the publisher counted is either accepted or quarantined as truncated.
    assert (
        len(psc_records) + q.quarantined["invalid_json"]
        == (out.trailer["persons_of_significant_control_count"])
    )
    assert len(statements) == out.trailer["statements_count"]


def test_ingest_agrees_with_profile(run):
    out, companies, q, p = run
    assert q.records_read == p["lines"]
    assert q.quarantined == {"invalid_json": len(p["invalid_json"])}
    assert q.dropped["repeated_identical_record"] == p["warnings"]["repeated_identical_record"]
    assert len(out.records) == sum(p["unique_records_by_kind"].values())
    assert len(companies) == p["companies_normalised"]
    assert q.fixed["company_number_normalised"] == p["company_numbers_changed_by_normalisation"]
    assert q.fixed["ceased_on_datetime"] == p["warnings"]["ceased_on_datetime_format"]


def test_classify_agrees_with_profile(run):
    _, _, q, p = run
    w = p["warnings"]
    assert sum(q.ceased_excluded.values()) == sum(p["ceased_by_kind"].values())
    assert dict(q.corporate_edges) == p["current_corporate_psc_resolution"]
    assert (
        q.warnings["same_person_multiple_registrations"] == w["same_person_multiple_registrations"]
    )
    assert q.warnings["notified_after_snapshot"] == w["notified_after_snapshot"]
    assert q.warnings["ceased_before_notified"] == w["ceased_before_notified"]


def test_resolve_agrees_with_profile(run):
    from psc_pipeline.resolve import resolve_all

    out, companies, q, p = run
    records = list(resolve_all(companies, snapshot_date(out.trailer, SAMPLE), q))
    g = p["graph"]
    assert len(records) == p["companies_normalised"]
    assert q.max_depth == max(int(k) for k in g["max_levels_above_company_histogram"])
    assert q.resolution["companies_on_a_cycle"] == g["companies_in_a_cycle"]
    assert q.resolution["self_owning_companies"] == g["self_owning_companies"]
    assert q.resolution["responses_truncated"] == 0


def test_dq_report_on_sample_agrees_with_profile(tmp_path):
    from psc_pipeline.pipeline import run as run_pipeline

    p = json.loads(PROFILE.read_text())
    report = run_pipeline(SAMPLE, tmp_path).report
    assert report["status"] == "ok", report["problems"]
    assert all(c["ok"] for c in report["reconciliation"])
    assert report["input"]["lines_read"] == p["lines"]
    assert report["input"]["quarantined_by_reason"] == {"invalid_json": len(p["invalid_json"])}
    assert report["input"]["accepted_by_kind"] == p["unique_records_by_kind"]
    assert report["current_records"]["current_by_kind"] == p["current_by_kind"]
    assert report["current_records"]["ceased_excluded_by_kind"] == p["ceased_by_kind"]
    assert report["corporate_pscs"]["outcomes"] == p["current_corporate_psc_resolution"]
    assert report["ownership_chains"]["max_depth"] == 22
