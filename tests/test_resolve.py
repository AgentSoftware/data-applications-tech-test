import itertools

from psc_pipeline.classify import classify
from psc_pipeline.ingest import ingest
from psc_pipeline.quality import Quality
from psc_pipeline.resolve import (
    cyclic_companies,
    parent_graph,
    resolve_all,
    resolve_company,
)

from .conftest import corporate, individual, lines, record, statement

SNAPSHOT = "2026-10-29"


def build(*objs):
    q = Quality()
    companies = classify(ingest(lines(*objs), q).records, SNAPSHOT, q)
    return companies, q


def resolve(start, *objs, cap=50):
    companies, _ = build(*objs)
    graph = parent_graph(companies)
    record_, stats = resolve_company(
        start, companies, graph, cyclic_companies(graph), SNAPSHOT, cap=cap
    )
    return record_, stats


def names_by_level(rec):
    return {lv["level"]: [p["name"] for p in lv["persons"]] for lv in rec["levels"]}


def test_task_md_example_ada_bo_cy():
    # TASK.md: ZZ000003 -> ZZ000002 -> ZZ000001; Ada at 0, Bo at 1, Cy at 2.
    rec, stats = resolve(
        "ZZ000001",
        individual("ZZ000001", name="Ada"),
        corporate("ZZ000001", reg="ZZ000002"),
        individual("ZZ000002", name="Bo"),
        corporate("ZZ000002", reg="ZZ000003"),
        individual("ZZ000003", name="Cy"),
    )
    assert names_by_level(rec) == {0: ["Ada"], 1: ["Bo"], 2: ["Cy"]}
    cy = rec["levels"][2]["persons"][0]
    assert cy["path"] == ["ZZ000001", "ZZ000002", "ZZ000003"]
    assert [v["company_number"] for v in cy["via"]] == ["ZZ000003"]
    assert cy["via"][0]["natures_of_control"] == ["ownership-of-shares-75-to-100-percent"]
    assert "natures_of_control" not in cy  # natures live on via, per company
    assert rec["cycle_detected"] is False and rec["truncated"] is False
    assert stats["depth"] == 2


def test_upper_company_only_sees_its_own_chain():
    rec, _ = resolve(
        "ZZ000002",
        individual("ZZ000001", name="Ada"),
        corporate("ZZ000001", reg="ZZ000002"),
        individual("ZZ000002", name="Bo"),
    )
    assert names_by_level(rec) == {0: ["Bo"]}


def test_cycle_terminates_and_is_flagged():
    rec, _ = resolve(
        "ZZ000001",
        individual("ZZ000001", name="Ada"),
        corporate("ZZ000001", reg="ZZ000002"),
        individual("ZZ000002", name="Bo"),
        corporate("ZZ000002", reg="ZZ000001"),
    )
    assert names_by_level(rec) == {0: ["Ada"], 1: ["Bo"]}
    assert rec["cycle_detected"] is True


def test_self_owning_company():
    rec, _ = resolve(
        "ZZ000001", individual("ZZ000001", name="Ada"), corporate("ZZ000001", reg="ZZ000001")
    )
    assert names_by_level(rec) == {0: ["Ada"]}
    assert rec["cycle_detected"] is True


def test_cycle_further_up_the_chain_is_flagged():
    rec, _ = resolve(
        "ZZ000001",
        corporate("ZZ000001", reg="ZZ000002"),
        corporate("ZZ000002", reg="ZZ000003"),
        corporate("ZZ000003", reg="ZZ000002"),
        individual("ZZ000003", name="Cy"),
    )
    assert names_by_level(rec) == {2: ["Cy"]}  # empty levels 0 and 1 are left out
    assert rec["cycle_detected"] is True


def test_diamond_visits_shared_parent_once():
    # S owned by A and B; both owned by D. D's person appears once, at level 2.
    rec, _ = resolve(
        "ZZ000001",
        corporate("ZZ000001", reg="ZZ000002"),
        corporate("ZZ000001", reg="ZZ000003"),
        corporate("ZZ000002", reg="ZZ000004"),
        corporate("ZZ000003", reg="ZZ000004"),
        individual("ZZ000004", name="Dee"),
    )
    assert names_by_level(rec) == {2: ["Dee"]}
    dee = rec["levels"][0]["persons"][0]
    assert [v["company_number"] for v in dee["via"]] == ["ZZ000004"]
    assert dee["path"] == ["ZZ000001", "ZZ000002", "ZZ000004"]  # one shortest path
    assert rec["cycle_detected"] is False


def test_same_person_via_two_companies_at_one_level_keeps_each_companys_control():
    rec, stats = resolve(
        "ZZ000001",
        corporate("ZZ000001", reg="ZZ000002"),
        corporate("ZZ000001", reg="ZZ000003"),
        individual(
            "ZZ000002", name="Pat", natures_of_control=["ownership-of-shares-75-to-100-percent"]
        ),
        individual("ZZ000003", name="Pat", natures_of_control=["significant-influence-or-control"]),
    )
    [pat] = rec["levels"][0]["persons"]
    assert rec["levels"][0]["level"] == 1
    assert [(v["company_number"], v["natures_of_control"]) for v in pat["via"]] == [
        ("ZZ000002", ["ownership-of-shares-75-to-100-percent"]),
        ("ZZ000003", ["significant-influence-or-control"]),
    ]
    assert len(pat["source_records"]) == 2
    assert stats["multi_via"] == 1


def test_person_appears_once_at_lowest_level():
    rec, stats = resolve(
        "ZZ000001",
        individual("ZZ000001", name="Ada"),
        corporate("ZZ000001", reg="ZZ000002"),
        individual("ZZ000002", name="Ada"),
        individual("ZZ000002", name="Bo"),
    )
    assert names_by_level(rec) == {0: ["Ada"], 1: ["Bo"]}
    assert stats["seen_at_lower_level"] == 1


def test_different_people_with_the_same_name_are_kept_apart():
    rec, _ = resolve(
        "ZZ000001",
        individual("ZZ000001", name="Sam", year=1960),
        corporate("ZZ000001", reg="ZZ000002"),
        individual("ZZ000002", name="Sam", year=1990),
    )
    assert names_by_level(rec) == {0: ["Sam"], 1: ["Sam"]}


def test_unresolved_and_non_person_controllers_appear_at_their_level():
    rec, _ = resolve(
        "ZZ000001",
        corporate("ZZ000001", reg="ZZ000002"),
        corporate("ZZ000002", reg="B123456", name="Lux SARL", country="Luxembourg", place="RCS"),
        record("ZZ000002", "legal-person-person-with-significant-control", name="HM Treasury"),
        individual("ZZ000002", name="Bo"),
    )
    [lv] = rec["levels"]
    assert lv["level"] == 1
    [lux] = lv["unresolved"]
    assert lux["reason"] == "foreign_registration"
    assert lux["via"][0]["company_number"] == "ZZ000002"
    assert lux["path"] == ["ZZ000001", "ZZ000002"]
    assert [x["name"] for x in lv["non_person_controllers"]] == ["HM Treasury"]


def test_statements_from_the_whole_chain_are_tagged_with_company_and_level():
    rec, _ = resolve(
        "ZZ000001",
        corporate("ZZ000001", reg="ZZ000002"),
        statement("ZZ000002", text="no-individual-or-entity-with-signficant-control"),
    )
    assert rec["levels"] == []  # nobody to show...
    assert rec["statements"] == [  # ...and the reason why
        {
            "statement": "no-individual-or-entity-with-signficant-control",
            "notified_on": "2020-01-01",
            "company_number": "ZZ000002",
            "level": 1,
        }
    ]


def test_safety_cap_truncates_and_flags():
    chain = [f"ZZ00000{i}" for i in range(1, 6)]
    objs = [corporate(a, reg=b) for a, b in itertools.pairwise(chain)]
    objs.append(individual(chain[-1], name="Top"))
    rec, _ = resolve(chain[0], *objs, cap=2)
    assert rec["truncated"] is True
    assert names_by_level(rec) == {}  # Top is at level 4, beyond the cap


def test_cyclic_companies():
    graph = {"A": ["B"], "B": ["C"], "C": ["B"], "D": ["D"], "E": ["A"], "F": []}
    assert cyclic_companies(graph) == {"B", "C", "D"}


def test_cyclic_companies_handles_long_chains_without_recursion():
    graph = {str(i): [str(i + 1)] for i in range(5000)}
    graph["5000"] = ["0"]  # one giant cycle
    assert len(cyclic_companies(graph)) == 5001


def test_resolve_all_counts_into_quality():
    companies, q = build(
        individual("ZZ000001", name="Ada"),
        corporate("ZZ000001", reg="ZZ000002"),
        corporate("ZZ000002", reg="ZZ000001"),
        statement("ZZ000003"),
    )
    records = list(resolve_all(companies, SNAPSHOT, q))
    assert [r["company_number"] for r in records] == ["ZZ000001", "ZZ000002", "ZZ000003"]
    assert q.resolution["records"] == 3
    assert q.resolution["responses_with_cycle"] == 2
    assert q.resolution["companies_on_a_cycle"] == 2
    assert q.max_depth == 1


def test_missing_middle_name_is_the_same_person_across_levels():
    # KAN-14 hand trace of 09848973: "Georgia Pinoby" at level 0 and "Georgia Ferdinand Pinoby"
    # (same birth month) at level 2 were shown twice. Same person: once, at the lowest level.
    def georgia(company, middle=None):
        elements = {"title": "Mr", "forename": "Georgia", "surname": "Pinoby"}
        if middle:
            elements["middle_name"] = middle
        full = " ".join(filter(None, ("Mr Georgia", middle, "Pinoby")))
        return individual(company, name=full, year=1973, month=10, name_elements=elements)

    rec, stats = resolve(
        "ZZ000001",
        georgia("ZZ000001"),
        corporate("ZZ000001", reg="ZZ000002"),
        individual("ZZ000002", name="Mihael Mace"),
        corporate("ZZ000002", reg="ZZ000003"),
        georgia("ZZ000003", middle="Ferdinand"),
    )
    assert names_by_level(rec) == {0: ["Mr Georgia Pinoby"], 1: ["Mihael Mace"]}
    assert stats["seen_at_lower_level"] == 1
