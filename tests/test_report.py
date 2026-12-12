import gzip
import json

import pytest

from psc_pipeline.pipeline import run
from psc_pipeline.quality import Quality
from psc_pipeline.report import build_report

from .conftest import corporate, individual, lines, statement, trailer


def report_for(quality, trailer_data):
    return build_report(
        quality,
        input_path="x.gz",
        snapshot_date="2026-10-29",
        trailer=trailer_data,
        records_written=1,
        rows_loaded=None,
        dry_run=False,
        duration_s=0.1,
    )


def quality(accepted_psc=10, statements=2, quarantined=0, read=100):
    q = Quality(records_read=read)
    q.accepted["individual-person-with-significant-control"] = accepted_psc
    q.accepted["persons-with-significant-control-statement"] = statements
    if quarantined:
        q.quarantined["invalid_json"] = quarantined
    return q


def checks(report):
    return {c["check"]: c["ok"] for c in report["reconciliation"]}


def test_reconciles_when_quarantine_explains_the_gap():
    t = {"persons_of_significant_control_count": 13, "statements_count": 2, "exemptions_count": 0}
    # 3 of 10,000 lines quarantined: under the 0.1% threshold, so nothing to flag.
    r = report_for(quality(accepted_psc=10, quarantined=3, read=10_000), t)
    assert checks(r) == {"psc_count": True, "statements_count": True, "exemptions_count": True}
    assert r["status"] == "ok"


@pytest.mark.parametrize(
    "accepted,quarantined",
    [(9, 3), (14, 0)],  # records missing beyond what was quarantined; more records than published
)
def test_reconciliation_fails_when_counts_dont_add_up(accepted, quarantined):
    t = {"persons_of_significant_control_count": 13, "statements_count": 2, "exemptions_count": 0}
    r = report_for(quality(accepted_psc=accepted, quarantined=quarantined), t)
    assert checks(r)["psc_count"] is False
    assert r["status"] == "attention" and "psc_count" in r["problems"]


def test_missing_trailer_is_a_problem():
    r = report_for(quality(), None)
    assert r["status"] == "attention" and "trailer_present" in r["problems"]


def test_threshold_breach_is_reported_not_raised():
    t = {"persons_of_significant_control_count": 15, "statements_count": 2, "exemptions_count": 0}
    r = report_for(quality(accepted_psc=10, quarantined=5, read=17), t)
    breach = next(c for c in r["thresholds"] if c["check"] == "quarantine_rate")
    assert breach["breached"] and breach["value"] == pytest.approx(5 / 17, abs=1e-6)
    assert r["status"] == "attention" and r["problems"] == ["quarantine_rate"]


def snapshot_file(tmp_path, *objs):
    path = tmp_path / "psc-snapshot-2026-10-29.txt.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.write("\n".join(lines(*objs)) + "\n")
    return path


def test_run_writes_report_and_quarantine_files(tmp_path):
    good = individual("ZZ000001")
    cut = json.dumps(individual("ZZ000002"))[:60]
    src = snapshot_file(
        tmp_path,
        good,
        corporate("ZZ000001", reg="B1", country="Luxembourg", place="RCS"),
        statement("ZZ000001"),
        cut,
        trailer(persons_of_significant_control_count=3, statements_count=1, exemptions_count=0),
    )
    result = run(src, tmp_path / "out")
    report = json.loads(result.report_file.read_text())
    assert report == result.report
    assert report["input"]["quarantined_by_reason"] == {"invalid_json": 1}
    assert report["corporate_pscs"]["outcomes"] == {"foreign_registration": 1}
    assert all(c["ok"] for c in report["reconciliation"])
    [q] = map(json.loads, (tmp_path / "out" / "quarantine.jsonl").read_text().splitlines())
    assert q["reason"] == "invalid_json" and q["line"] == 4 and q["raw"] == cut


def test_report_is_written_even_if_the_database_load_fails(tmp_path):
    src = snapshot_file(tmp_path, individual("ZZ000001"), trailer())
    with pytest.raises(Exception):  # noqa: B017 - any connection error will do
        run(src, tmp_path / "out", database_url="postgresql://nobody@127.0.0.1:1/none")
    report = json.loads((tmp_path / "out" / "dq_report.json").read_text())
    assert report["run"]["records_written"] == 1 and report["run"]["rows_loaded"] is None
