import pytest

from psc_pipeline.normalise import (
    is_current,
    jurisdiction,
    normalise_company_number,
    normalise_date,
    person_key,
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


def test_person_key_matches_on_name_and_birth_month():
    a = {
        "kind": "individual-person-with-significant-control",
        "name": "Mr  Ada  LOVELACE",
        "date_of_birth": {"year": 1980, "month": 1},
        "links": {"self": "a"},
    }
    b = {**a, "name": "mr ada lovelace", "links": {"self": "b"}}
    c = {**a, "date_of_birth": {"year": 1980, "month": 2}, "links": {"self": "c"}}
    assert person_key(a) == person_key(b)
    assert person_key(a) != person_key(c)


def test_person_key_never_merges_unidentifiable_records():
    no_dob = {
        "kind": "individual-person-with-significant-control",
        "name": "Ada",
        "links": {"self": "x"},
    }
    no_dob2 = {**no_dob, "links": {"self": "y"}}
    secure = {"kind": "super-secure-person-with-significant-control", "links": {"self": "s"}}
    secure2 = {**secure, "links": {"self": "t"}}
    assert person_key(no_dob) != person_key(no_dob2)
    assert person_key(secure) != person_key(secure2)


def test_person_key_ignores_titles():
    # 61 people in the sample appear both with and without a title.
    base = {
        "kind": "individual-person-with-significant-control",
        "date_of_birth": {"year": 1970, "month": 4},
    }
    with_title = {
        **base,
        "name": "Mr Niall Villarrealson Mcgarraghy",
        "name_elements": {
            "title": "Mr",
            "forename": "Niall",
            "middle_name": "Villarrealson",
            "surname": "Mcgarraghy",
        },
        "links": {"self": "a"},
    }
    without = {
        **base,
        "name": "Niall Villarrealson Mcgarraghy",
        "name_elements": {
            "forename": "Niall",
            "middle_name": "Villarrealson",
            "surname": "Mcgarraghy",
        },
        "links": {"self": "b"},
    }
    other_middle = {
        **without,
        "name_elements": {"forename": "Niall", "surname": "Mcgarraghy"},
        "links": {"self": "c"},
    }
    assert person_key(with_title) == person_key(without)
    assert person_key(with_title) != person_key(other_middle)
