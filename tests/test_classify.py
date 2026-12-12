from psc_pipeline.classify import classify
from psc_pipeline.ingest import ingest
from psc_pipeline.quality import Quality

from .conftest import corporate, individual, lines, record, statement

SNAPSHOT = "2026-10-29"


def run(*objs):
    q = Quality()
    out = ingest(lines(*objs), q)
    return classify(out.records, SNAPSHOT, q), q


def test_ceased_records_are_excluded_and_counted():
    companies, q = run(
        individual("01234567", name="Now"),
        individual("01234567", name="Gone", ceased_on="2021-01-01"),
        record("01234567", "super-secure-person-with-significant-control", ceased=True),
        statement("01234567", ceased_on="2021-01-01"),
    )
    assert [p["name"] for p in companies["01234567"].persons.values()] == ["Now"]
    assert companies["01234567"].statements == []
    assert sum(q.ceased_excluded.values()) == 3


def test_ceased_before_notified_is_a_warning():
    _, q = run(individual("01234567", notified_on="2020-05-01", ceased_on="2020-01-01"))
    assert q.warnings["ceased_before_notified"] == 1


def test_kinds_are_split_per_spec():
    c = "01234567"
    companies, _ = run(
        individual(c),
        record(
            c, "individual-beneficial-owner", name="Bo", date_of_birth={"year": 1970, "month": 3}
        ),
        record(
            c,
            "super-secure-person-with-significant-control",
            description="super-secure-persons-with-significant-control",
        ),
        record(c, "legal-person-person-with-significant-control", name="HM Treasury"),
        record(c, "corporate-entity-beneficial-owner", name="Overseas Holdings SA"),
        statement(c),
        record(c, "exemptions", exemptions={"psc-exempt-as-trading-on-regulated-market": {}}),
    )
    co = companies[c]
    assert sorted(p["kind"] for p in co.persons.values()) == [
        "individual-beneficial-owner",
        "individual-person-with-significant-control",
        "super-secure-person-with-significant-control",
    ]
    secure = next(p for p in co.persons.values() if p["redacted"])
    assert secure["name"] is None
    assert [x["name"] for x in co.non_person_controllers] == ["HM Treasury", "Overseas Holdings SA"]
    assert len(co.statements) == 1 and len(co.exemptions) == 1


def test_company_with_only_statements_still_gets_an_entry():
    companies, _ = run(statement("01234567"))
    assert companies["01234567"].persons == {} and len(companies["01234567"].statements) == 1


def test_future_notified_on_is_kept_and_flagged():
    companies, q = run(individual("01234567", notified_on="2026-12-31"))
    assert next(iter(companies["01234567"].persons.values()))["flags"] == [
        "notified_after_snapshot"
    ]
    assert q.warnings["notified_after_snapshot"] == 1


def test_followable_corporate_psc_becomes_an_edge():
    companies, q = run(corporate("ZZ000001", reg="zz000002"), individual("ZZ000002"))
    edge = companies["ZZ000001"].edges[0]
    assert edge.parent == "ZZ000002" and not edge.on_number_only
    assert q.corporate_edges == {"followable": 1}


def test_registration_number_is_normalised_before_matching():
    companies, _ = run(corporate("01234567", reg=" 7654321"), individual("07654321"))
    assert companies["01234567"].edges[0].parent == "07654321"


def test_unknown_jurisdiction_followed_on_number_only():
    companies, q = run(
        corporate("01234567", reg="07654321", country="N/A", place=""), individual("07654321")
    )
    assert companies["01234567"].edges[0].on_number_only
    assert q.corporate_edges == {"followable_on_number_only": 1}


def test_unresolvable_corporate_pscs_carry_a_reason():
    c = "01234567"
    companies, q = run(
        individual("02923466"),  # a UK company whose number a Delaware company shares
        corporate(c, reg=None, name="No Number Ltd"),
        corporate(c, reg="B123456", name="Lux SARL", country="Luxembourg", place="RCS Luxembourg"),
        corporate(c, reg="09999999", name="Missing Ltd"),
        corporate(c, reg="2923466", name="Delaware Inc", country="Delaware", place="Delaware"),
    )
    reasons = {u["name"]: u["reason"] for u in companies[c].unresolved}
    assert reasons == {
        "No Number Ltd": "no_registration_number",
        "Lux SARL": "foreign_registration",
        "Missing Ltd": "not_in_snapshot",
        "Delaware Inc": "foreign_number_collision",
    }
    assert companies[c].edges == []
    assert sum(q.corporate_edges.values()) == 4


def test_same_person_twice_at_one_company_is_merged_without_losing_control():
    c = "01234567"
    companies, q = run(
        individual(
            c,
            name="Mr Ada Lovelace",
            notified_on="2017-04-07",
            natures_of_control=["ownership-of-shares-25-to-50-percent"],
        ),
        individual(
            c,
            name="MR ADA  LOVELACE",
            notified_on="2016-07-20",
            natures_of_control=["right-to-appoint-and-remove-directors"],
        ),
    )
    [person] = companies[c].persons.values()
    assert person["natures_of_control"] == [
        "ownership-of-shares-25-to-50-percent",
        "right-to-appoint-and-remove-directors",
    ]
    assert person["notified_on"] == "2016-07-20"
    assert len(person["source_records"]) == 2
    assert q.warnings["same_person_multiple_registrations"] == 1


def test_people_with_different_birth_months_are_not_merged():
    c = "01234567"
    companies, q = run(individual(c, month=1), individual(c, month=2))
    assert len(companies[c].persons) == 2
    assert q.warnings["same_person_multiple_registrations"] == 0


def test_individuals_without_birth_dates_are_never_merged():
    c = "01234567"
    companies, q = run(individual(c, year=None), individual(c, year=None))
    assert len(companies[c].persons) == 2
    assert q.warnings["person_missing_date_of_birth"] == 2
