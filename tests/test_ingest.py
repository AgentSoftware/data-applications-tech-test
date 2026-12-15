import json

import pytest

from psc_pipeline.ingest import ingest, snapshot_date
from psc_pipeline.quality import Quality

from .conftest import individual, lines, record, statement, trailer


def run(*objs):
    q = Quality()
    return ingest(lines(*objs), q), q


def test_valid_records_pass_through():
    out, q = run(individual("01234567"), statement("01234567"))
    assert [r.company_number for r in out.records] == ["01234567", "01234567"]
    assert q.quarantined == {} and q.records_read == 2


def test_truncated_json_is_quarantined_with_line_number():
    good = json.dumps(individual("01234567"))
    cut = good[: len(good) // 2]  # the sample's 3 bad lines are records cut off mid-way
    out, q = run(good, cut)
    assert q.quarantined == {"invalid_json": 1}
    assert q.quarantine[0]["line"] == 2 and q.quarantine[0]["raw"] == cut


def test_trailer_is_kept_aside_not_treated_as_a_record():
    out, q = run(individual("01234567"), trailer(persons_of_significant_control_count=1))
    assert len(out.records) == 1
    assert out.trailer["persons_of_significant_control_count"] == 1
    assert q.quarantined == {}


@pytest.mark.parametrize(
    "obj,reason",
    [
        ({"company_number": "01234567"}, "missing_data"),
        (record("01234567", "some-new-kind"), "unknown_kind"),
        (individual("12-3456789", self_company="12-3456789"), "invalid_company_number"),
        (individual("01234567", self_company="07654321"), "company_number_mismatch"),
        (individual("01234567", name=""), "missing_required_field"),
        (statement("01234567", text=""), "missing_required_field"),
        (individual("01234567", notified_on="2020-02-30"), "invalid_date"),
        (individual("01234567", ceased_on="soon"), "invalid_date"),
    ],
)
def test_each_quarantine_reason(obj, reason):
    out, q = run(obj)
    assert out.records == []
    assert q.quarantined == {reason: 1}


def test_missing_self_link_is_quarantined():
    obj = individual("01234567")
    del obj["data"]["links"]
    out, q = run(obj)
    assert q.quarantined == {"missing_self_link": 1}


def test_company_numbers_are_normalised_and_counted_as_fixed():
    out, q = run(individual(" 1234567", self_company="01234567"), individual("sc123456"))
    assert [r.company_number for r in out.records] == ["01234567", "SC123456"]
    assert q.fixed["company_number_normalised"] == 2


def test_datetime_ceased_on_is_truncated_and_counted():
    obj = record(
        "01234567",
        "super-secure-person-with-significant-control",
        ceased=True,
        ceased_on="2026-09-22T00:00:00Z",
    )
    out, q = run(obj)
    assert out.records[0].data["ceased_on"] == "2026-09-22"
    assert q.fixed["ceased_on_datetime"] == 1


def test_repeated_identical_record_is_dropped_once():
    obj = individual(" 1234567", self_company="01234567")
    out, q = run(obj, individual("07654321"), obj)
    assert len(out.records) == 2
    assert q.dropped == {"repeated_identical_record": 1}
    assert q.fixed["company_number_normalised"] == 1  # the repeat isn't counted as fixed again


def test_repeated_conflicting_record_quarantines_every_copy():
    a = individual("01234567")
    b = json.loads(json.dumps(a))
    b["data"]["natures_of_control"] = ["voting-rights-25-to-50-percent"]
    other = individual("07654321")
    out, q = run(a, other, b, a)
    assert [r.company_number for r in out.records] == ["07654321"]
    assert q.quarantined == {"repeated_conflicting_record": 3}
    assert sorted(x["line"] for x in q.quarantine) == [1, 3, 4]


def test_blank_lines_are_ignored():
    out, q = run(individual("01234567"), "", "   ")
    assert len(out.records) == 1 and q.records_read == 1


def test_snapshot_date():
    assert snapshot_date({"generated_at": "2026-10-29T07:08:01Z"}, "x.gz") == "2026-10-29"
    assert snapshot_date(None, "data/psc-snapshot-2026-10-29-sample.txt.gz") == "2026-10-29"
    with pytest.raises(ValueError):
        snapshot_date(None, "data/sample.txt.gz")
