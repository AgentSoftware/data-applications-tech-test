import pytest

from psc_pipeline.normalise import (
    PersonIndex,
    identity,
    is_current,
    jurisdiction,
    normalise_company_number,
    normalise_date,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("01234567", "01234567"),
        (" 01234567", "01234567"),  # leading space (161 in the sample)
        ("01234567  ", "01234567"),  # trailing spaces
        ("1234567", "01234567"),  # lost leading zero
        ("123456", "00123456"),
        ("99999", "00099999"),
        ("sc123456", "SC123456"),  # lowercase prefix
        ("oc12345", "OC012345"),  # prefix with short digits
        ("Ni123456", "NI123456"),
        ("R0000134", "R0000134"),  # old Northern Ireland format
        (" SC123456 ", "SC123456"),
    ],
)
def test_company_number_normalisation(raw, expected):
    assert normalise_company_number(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "123456789",  # too long
        "Aaa-123.456.789",  # foreign registration format
        "12-3456789",
        "N/A",
        "SC1234567",  # prefix + 7 digits is too long
    ],
)
def test_invalid_company_numbers(raw):
    assert normalise_company_number(raw) is None


def test_dates():
    assert normalise_date("2020-01-02") == ("2020-01-02", False)
    assert normalise_date("2026-09-22T00:00:00Z") == ("2026-09-22", True)  # super-secure format
    assert normalise_date(None) == (None, False)
    with pytest.raises(ValueError):
        normalise_date("2020-13-01")
    with pytest.raises(ValueError):
        normalise_date("yesterday")


@pytest.mark.parametrize(
    "ident,expected",
    [
        ({"country_registered": "England", "place_registered": "Companies House"}, "uk"),
        ({"country_registered": "Gb-Eng"}, "uk"),
        ({"country_registered": "Gbr"}, "uk"),
        ({"country_registered": "", "legal_authority": "Companies Act 2006"}, "uk"),
        ({"place_registered": "Registrar of Companies for England and Wales"}, "uk"),
        ({"country_registered": "Delaware", "place_registered": "Delaware"}, "foreign"),
        ({"country_registered": "United States"}, "foreign"),
        ({"country_registered": "Luxembourg"}, "foreign"),
        ({"country_registered": "N/A"}, "unknown"),
        ({}, "unknown"),
        (None, "unknown"),
    ],
)
def test_jurisdiction(ident, expected):
    assert jurisdiction(ident) == expected


def test_jurisdiction_does_not_match_uk_inside_other_words():
    # "uk" must be a whole word: Ukraine isn't the UK.
    assert jurisdiction({"country_registered": "Ukraine"}) == "foreign"


def test_is_current():
    assert is_current({})
    assert not is_current({"ceased_on": "2020-01-01"})
    assert not is_current({"ceased": True})  # super-secure records use a boolean
    assert is_current({"ceased": False})


def same(*records):
    """Feed records through one PersonIndex; return which first record each matched (or itself)."""
    index = PersonIndex()
    return [
        index.match_or_add(identity(r), r["links"]["self"]) or r["links"]["self"] for r in records
    ]


def person(self_link, forename="Niall", surname="Mcgarraghy", middle=None, title=None, month=4):
    elements = {"forename": forename, "surname": surname}
    if middle:
        elements["middle_name"] = middle
    if title:
        elements["title"] = title
    return {
        "kind": "individual-person-with-significant-control",
        "name": " ".join(filter(None, (title, forename, middle, surname))),
        "name_elements": elements,
        "date_of_birth": {"year": 1970, "month": month},
        "links": {"self": self_link},
    }


def test_matches_on_name_and_birth_month_using_display_name_when_no_elements():
    a = {
        "kind": "individual-person-with-significant-control",
        "name": "Mr  Ada  LOVELACE",
        "date_of_birth": {"year": 1980, "month": 1},
        "links": {"self": "a"},
    }
    b = {**a, "name": "mr ada lovelace", "links": {"self": "b"}}
    c = {**a, "date_of_birth": {"year": 1980, "month": 2}, "links": {"self": "c"}}
    assert same(a, b, c) == ["a", "a", "c"]


def test_never_merges_unidentifiable_records():
    no_dob = {
        "kind": "individual-person-with-significant-control",
        "name": "Ada",
        "links": {"self": "x"},
    }
    secure = {"kind": "super-secure-person-with-significant-control", "links": {"self": "s"}}
    assert same(no_dob, {**no_dob, "links": {"self": "y"}}) == ["x", "y"]
    assert same(secure, {**secure, "links": {"self": "t"}}) == ["s", "t"]


def test_ignores_titles():
    # 61 people in the sample appear both with and without a title.
    assert same(
        person("a", middle="Villarrealson", title="Mr"), person("b", middle="Villarrealson")
    ) == ["a", "a"]


def test_missing_middle_name_matches_either_way():
    # KAN-14 hand trace: "Georgia Pinoby" and "Georgia Ferdinand Pinoby", same birth month.
    assert same(person("a"), person("b", middle="Ferdinand")) == ["a", "a"]
    assert same(person("a", middle="Ferdinand"), person("b")) == ["a", "a"]


def test_different_middle_names_or_birth_months_stay_separate():
    assert same(person("a", middle="Paul"), person("b", middle="Peter")) == ["a", "b"]
    assert same(person("a"), person("b", month=5)) == ["a", "b"]


def test_blank_middle_name_cannot_join_two_different_middle_names():
    # Once "Niall" has matched "Niall Paul", a later "Niall Peter" is someone else.
    assert same(person("a"), person("b", middle="Paul"), person("c", middle="Peter")) == [
        "a",
        "a",
        "c",
    ]
