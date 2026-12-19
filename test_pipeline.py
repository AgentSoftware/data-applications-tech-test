import gzip
import json
import os
import unittest
from collections import Counter
from contextlib import redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import psc_pipeline as p

DAY = date(2026, 10, 29)


def person(name, kind=p.PERSON, **extra):
    return dict(kind=kind, notified_on="2020-01-01", name=name, **extra)


def statement(code, **extra):
    return dict(kind=p.STATEMENT, statement=code, notified_on="2020-01-01", **extra)


def owner(number, country="England", kind=p.CORPORATE, **extra):
    return dict(
        kind=kind,
        notified_on="2020-01-01",
        identification={"registration_number": number, "country_registered": country},
        **extra,
    )


class GraphTests(unittest.TestCase):
    def resolve(self, rows):
        stats = Counter()
        graph = p.build_graph({str(i): row for i, row in enumerate(rows)}, DAY, stats)
        return p.lookup(graph, rows[0][0], DAY, stats)

    def test_unidentified_controller_upstream_keeps_known_people(self):
        result = self.resolve(
            [
                ("A", person("Jo")),
                ("A", owner("2")),
                ("00000002", statement("psc-exists-but-not-identified")),
            ]
        )
        self.assertFalse(result["is_complete"])
        self.assertFalse(result["declared_no_controllers"])
        self.assertEqual(result["levels"]["0"][0]["name"], "Jo")
        self.assertEqual(
            result["warnings"], ["statement:psc-exists-but-not-identified"]
        )

    def test_inactive_statements_do_not_change_current_result(self):
        result = self.resolve(
            [
                ("A", person("Jo")),
                (
                    "A",
                    statement(
                        "no-individual-or-entity-with-signficant-control",
                        ceased_on="2026-10-29",
                    ),
                ),
                (
                    "A",
                    dict(
                        statement("psc-details-not-confirmed"), notified_on="2026-10-30"
                    ),
                ),
            ]
        )
        self.assertTrue(result["is_complete"])
        self.assertFalse(result["declared_no_controllers"])
        self.assertEqual(result["warnings"], [])

    def test_no_declaration_inferred_from_empty_or_parent_records(self):
        for record, complete in [
            (
                statement(
                    "no-individual-or-entity-with-signficant-control-partnership"
                ),
                True,
            ),
            (statement("no-beneficial-owner-identified"), False),
            (person("Former", ceased_on="2023-01-01"), False),
            (owner("2"), False),
        ]:
            with self.subTest(record=record):
                result = self.resolve(
                    [
                        ("A", owner("2")),
                        ("00000002", record),
                        ("B", person("Unrelated")),
                    ]
                )
                self.assertEqual(result["levels"], {})
                self.assertFalse(result["declared_no_controllers"])
                self.assertEqual(result["is_complete"], complete)

    def test_beneficial_owners_keep_source_type_and_dates(self):
        result = self.resolve(
            [
                ("OE000001", person("Alex", p.BENEFICIAL)),
                ("OE000001", person("Past", p.BENEFICIAL, ceased_on="2026-10-29")),
                ("OE000001", owner("2", kind=p.CORPORATE_BENEFICIAL)),
                ("00000002", person("Jo")),
            ]
        )
        self.assertEqual(
            result["levels"],
            {
                "0": [
                    {
                        "name": "Alex",
                        "registration": "0",
                        "registered_company_number": "OE000001",
                        "type": "individual-beneficial-owner",
                    }
                ],
                "1": [
                    {
                        "name": "Jo",
                        "registration": "3",
                        "registered_company_number": "00000002",
                        "type": "individual-person-with-significant-control",
                    }
                ],
            },
        )
        self.assertEqual(result["warnings"], [])

    def test_short_uk_controller_numbers_keep_the_prefix_and_all_digits(self):
        for raw, target in [
            (" Sl32751 ", "SL032751"),
            ("Sc2042", "SC002042"),
            ("Ni43691", "NI043691"),
            ("Zc202", "ZC000202"),
        ]:
            with self.subTest(raw=raw):
                result = self.resolve([("A", owner(raw)), (target, person("Jo"))])
                self.assertEqual(result["levels"]["1"][0]["name"], "Jo")
                self.assertTrue(result["is_complete"])
                self.assertIsNone(p.number(raw))

    def test_no_guesses_for_invalid_or_foreign_controller_numbers(self):
        for raw, country, reason in [
            (None, "England", "missing_or_invalid_registration"),
            ("XY202", "England", "missing_or_invalid_registration"),
            ("SC-202", "Scotland", "missing_or_invalid_registration"),
            ("SC20Z", "Scotland", "missing_or_invalid_registration"),
            ("SC0000202", "Scotland", "missing_or_invalid_registration"),
            ("SC202", "Jersey", "foreign_or_uncertain_register"),
            ("SC203", "Scotland", "missing_target"),
        ]:
            with self.subTest(raw=raw, country=country):
                result = self.resolve(
                    [
                        ("A", owner(raw, country)),
                        ("SC000202", person("Wrong")),
                        ("XY000202", person("Wrong")),
                    ]
                )
                self.assertEqual(result["levels"], {})
                self.assertEqual(result["warnings"], [reason])
                self.assertFalse(result["is_complete"])

    def test_known_uk_labels_link_to_the_matching_company(self):
        for country in (
            " U.K. ",
            "U.K",
            "GB-ENG",
            "gb-nir",
            "UK-NIR",
            "Scotland, UK",
            "Scotland United Kingdom",
            "England/Wales",
            "England Wales",
            "England  and Wales",
            "England & Wales",
            "United Kingdom (England & Wales)",
            "United Kingdom - England and Wales",
        ):
            with self.subTest(country=country):
                result = self.resolve(
                    [("A", owner("2", country)), ("00000002", person("Jo"))]
                )
                self.assertEqual(result["levels"]["1"][0]["name"], "Jo")
                self.assertTrue(result["is_complete"])

    def test_unknown_or_foreign_labels_cannot_link_by_number_alone(self):
        for country in (
            "Engalnd",
            "United Kingdon",
            "United States",
            "England, USA",
            "GB-UNKNOWN",
            None,
        ):
            with self.subTest(country=country):
                result = self.resolve(
                    [("A", owner("2", country)), ("00000002", person("Wrong"))]
                )
                self.assertEqual(result["levels"], {})
                self.assertFalse(result["is_complete"])
                self.assertEqual(result["warnings"], ["foreign_or_uncertain_register"])

    def test_overseas_filing_register_fallback(self):
        for country, register, accepted in [
            (None, "Companies House, UK", True),
            (None, "Companies House Gibraltar", False),
            ("Jersey", "Companies House, UK", False),
            (None, "", False),
        ]:
            with self.subTest(country=country, register=register):
                corporate = owner("2", country, p.CORPORATE_BENEFICIAL)
                corporate["identification"]["place_registered"] = register
                result = self.resolve(
                    [("OE000001", corporate), ("00000002", person("Jo"))]
                )
                self.assertEqual("1" in result["levels"], accepted)
                self.assertEqual(
                    result["warnings"],
                    [] if accepted else ["foreign_or_uncertain_register"],
                )

    def test_diamond_cycle_and_shortcut(self):
        a, b, c, d, e = ["0000000" + str(n) for n in range(1, 6)]
        result = self.resolve(
            [
                (a, person("Ada")),
                (a, owner("2")),
                (a, owner("3")),
                (b, owner("4")),
                (c, owner("4")),
                (d, owner("1")),
                (b, owner("3")),
                (c, person("Bo")),
                (d, person("Cy")),
                (a, owner("5", ceased_on="2026-10-29")),
                (e, person("Excluded")),
            ]
        )
        self.assertEqual(
            {
                level: [x["name"] for x in people]
                for level, people in result["levels"].items()
            },
            {"0": ["Ada"], "1": ["Bo"], "2": ["Bo", "Cy"], "3": ["Cy"]},
        )

    def test_same_registration_at_two_levels(self):
        result = self.resolve(
            [
                ("00000001", owner("2")),
                ("00000001", owner("3")),
                ("00000002", owner("3")),
                ("00000003", person("Jo")),
            ]
        )
        entry = {
            "name": "Jo",
            "registration": "3",
            "type": p.PERSON,
            "registered_company_number": "00000003",
        }
        self.assertEqual(result["levels"], {"1": [entry], "2": [entry]})

    def test_unresolved_cycle_does_not_hide_behind_a_known_person(self):
        rows = [
            ("00000001", person("Jo")),
            ("00000001", owner("2")),
            ("00000002", owner("3")),
            ("00000003", owner("2")),
        ]
        result = self.resolve(rows)
        self.assertEqual(result["levels"]["0"][0]["name"], "Jo")
        self.assertFalse(result["is_complete"])
        self.assertEqual(result["warnings"], ["unresolved_ownership_chain"])

        # The loop can also have a valid exit. The company on that route
        # resolves the whole loop, even when reached through another branch.
        result = self.resolve(
            rows + [("00000003", owner("4")), ("00000004", person("Bo"))]
        )
        self.assertTrue(result["is_complete"])
        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["levels"]["3"][0]["name"], "Bo")

    def test_cycle_stops_only_the_route_that_revisits_a_company(self):
        # Both routes reach 4 at level 2. Only 1 -> 3 -> 4 can continue to 2.
        result = self.resolve(
            [
                ("00000001", owner("2")),
                ("00000001", owner("3")),
                ("00000002", owner("4")),
                ("00000003", owner("4")),
                ("00000004", owner("2")),
                ("00000002", person("Jo")),
                ("00000004", person("Sam")),
                ("00000004", owner("4")),
            ]
        )
        self.assertEqual(
            {
                level: [x["registration"] for x in entries]
                for level, entries in result["levels"].items()
            },
            {"1": ["5"], "2": ["6"], "3": ["5"]},
        )

    def test_same_name_keeps_distinct_registrations_across_levels(self):
        result = self.resolve(
            [
                ("00000001", person("Sam")),
                ("00000001", owner("2")),
                ("00000002", person("Sam")),
                ("00000002", owner("3")),
                ("00000003", person("Sam")),
            ]
        )
        self.assertEqual(
            {
                level: [(x["name"], x["registration"]) for x in entries]
                for level, entries in result["levels"].items()
            },
            {"0": [("Sam", "0")], "1": [("Sam", "2")], "2": [("Sam", "4")]},
        )

    def test_two_paths_to_same_registration_at_same_level_return_it_once(self):
        result = self.resolve(
            [
                ("00000001", owner("2")),
                ("00000001", owner("3")),
                ("00000002", owner("4")),
                ("00000003", owner("4")),
                ("00000004", person("Sam")),
            ]
        )
        self.assertEqual(
            result["levels"],
            {
                "2": [
                    {
                        "name": "Sam",
                        "registration": "4",
                        "type": p.PERSON,
                        "registered_company_number": "00000004",
                    }
                ]
            },
        )

    def test_registration_identity_and_as_of(self):
        result = self.resolve(
            [
                ("A", person("Sam")),
                ("A", person("Sam", ceased_on="2026-10-30")),
                ("A", person("Past", ceased_on="2026-10-29T00:00:00Z")),
                ("A", person("Bad", ceased_on="oops")),
                ("A", person(".")),
                ("A", dict(person("Later"), notified_on="2026-10-30")),
            ]
        )
        self.assertEqual([x["registration"] for x in result["levels"]["0"]], ["0", "1"])
        self.assertEqual(result["warnings"], ["invalid_date", "invalid_name"])

    def test_gaps_propagate_and_foreign_number_cannot_collide(self):
        result = self.resolve(
            [
                ("A", owner(" oc000001 ")),
                ("OC000001", owner("2", "Jersey")),
                ("OC000001", owner("3")),
                ("00000002", person("Wrong")),
            ]
        )
        self.assertEqual(result["levels"], {})
        self.assertEqual(
            result["warnings"], ["foreign_or_uncertain_register", "missing_target"]
        )


class DamageTests(unittest.TestCase):
    @patch.dict(os.environ, PSC_MAX_MALFORMED="100", PSC_MAX_MALFORMED_PERCENT="0.1")
    def test_limits_allow_equality_and_block_either_excess(self):
        for total, damaged, blocked in [
            (1000, 1, False),
            (1000, 2, True),
            (16000000, 100, False),
            (16000000, 101, True),
        ]:
            with (
                self.subTest(total=total, damaged=damaged),
                redirect_stdout(StringIO()) as log,
            ):
                stats = Counter(source_records=total, malformed=damaged)
                if blocked:
                    with self.assertRaisesRegex(ValueError, "Source damage"):
                        p.check_damage(stats, p.SNAPSHOT, DAY)
                else:
                    p.check_damage(stats, p.SNAPSHOT, DAY)
                event = json.loads(log.getvalue())
                self.assertEqual(event["publication_blocked"], blocked)
                self.assertEqual(event["severity"], "ERROR" if blocked else "WARNING")

    @patch.dict(os.environ, PSC_MAX_MALFORMED="2", PSC_MAX_MALFORMED_PERCENT="0.1")
    def test_full_report_before_blocking(self):
        with (
            redirect_stdout(StringIO()) as log,
            self.assertRaisesRegex(ValueError, "Source damage"),
        ):
            p.run(p.SNAPSHOT)
        report, event = [json.loads(line) for line in log.getvalue().splitlines()[-2:]]
        self.assertEqual(report["companies"], 29127)
        self.assertEqual(event["malformed"], 3)
        self.assertEqual(event["total"], 47677)
        self.assertTrue(event["publication_blocked"])


class InputTests(unittest.TestCase):
    def test_damaged_record_needs_two_matching_identifiers(self):
        prefix = b'{"company_number":"1234567","data":{"links":{'
        link = b'"self":"/company/01234567/persons-with-significant-control/individual/abc"'
        self.assertEqual(p.damaged_company(prefix + link), "01234567")
        for raw in [
            prefix,
            link,
            prefix + link.replace(b"01234567", b"99999999"),
            prefix + link + b"," + link,
            prefix + link[:-1],
        ]:
            self.assertIsNone(p.damaged_company(raw))

    def test_damage_warning_propagates_without_losing_valid_people(self):
        records = {"a": ("00000001", owner("2")), "b": ("00000002", person("Jo"))}
        graph = p.build_graph(records, DAY, Counter(), {"00000002"})
        for company, level in [("00000001", "1"), ("00000002", "0")]:
            result = p.lookup(graph, company, DAY, Counter())
            self.assertFalse(result["is_complete"])
            self.assertEqual(result["warnings"], ["malformed_source_record"])
            self.assertEqual(result["levels"][level][0]["name"], "Jo")

    def read(self, *rows):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.gz"
            with gzip.open(path, "wt") as out:
                for row in rows:
                    print(json.dumps(row), file=out)
            return p.read_snapshot(path, Counter())

    def test_only_identical_registration_is_deduplicated(self):
        first = {
            "company_number": "1",
            "data": person("Sam", links={"self": "/company/00000001/a"}),
        }
        second = {
            "company_number": "1",
            "data": person("Sam", links={"self": "/company/00000001/b"}),
        }
        footer = {
            "data": {
                "kind": p.TOTALS,
                "persons_of_significant_control_count": 2,
                "statements_count": 0,
                "exemptions_count": 0,
                "generated_at": "2026-10-29T07:08:01Z",
            }
        }
        day, records, affected = self.read(first, first, second, footer)
        graph = p.build_graph(records, day, Counter(), affected)
        result = p.lookup(graph, "00000001", day, Counter())
        self.assertCountEqual(
            [x["registration"] for x in result["levels"]["0"]],
            ["/company/00000001/a", "/company/00000001/b"],
        )

    def test_missing_or_inconsistent_totals(self):
        row = {
            "company_number": "1",
            "data": person("A", links={"self": "/company/00000001/a"}),
        }
        with self.assertRaisesRegex(ValueError, "Missing totals"):
            self.read(row)
        with self.assertRaisesRegex(ValueError, "Unreconciled"):
            self.read(
                row,
                {
                    "data": {
                        "kind": p.TOTALS,
                        "persons_of_significant_control_count": 2,
                        "statements_count": 0,
                        "exemptions_count": 0,
                    }
                },
            )
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.read(row, dict(row, data=dict(row["data"], name="B")))

    def test_sample(self):
        stats = Counter()
        day, records, affected = p.read_snapshot(p.SNAPSHOT, stats)
        self.assertEqual(day, DAY)
        self.assertEqual(
            (stats["malformed"], stats["duplicates"], stats["fixed_company"]),
            (3, 476, 715),
        )
        graph = p.build_graph(records, day, stats, affected)
        self.assertEqual(len(graph), 29127)
        self.assertEqual(graph["14681724"].owners, {"12105252", "02222017"})
        self.assertIn("SL011437", graph["08240307"].owners)
        self.assertIn("NI043691", graph["NI045488"].owners)
        self.assertIn("missing_target", graph["07351242"].gaps)
        self.assertEqual(graph["NI027153"].owners, {"NI018106", "NI019238"})
        self.assertEqual(affected, {"13611411", "10247997", "16697290"})
        for company in affected:
            damaged = p.lookup(graph, company, day, stats)
            self.assertEqual(damaged["levels"], {})
            self.assertFalse(damaged["is_complete"])
            self.assertFalse(damaged["declared_no_controllers"])
            self.assertEqual(damaged["warnings"], ["malformed_source_record"])
        downstream = p.lookup(graph, "13613701", day, stats)
        self.assertIn("malformed_source_record", downstream["warnings"])
        self.assertFalse(downstream["is_complete"])
        none = p.lookup(graph, "07694325", day, stats)
        self.assertTrue(none["declared_no_controllers"])
        self.assertTrue(none["is_complete"])
        self.assertEqual(none["levels"], {})
        unknown = p.lookup(graph, "08159099", day, stats)
        self.assertFalse(unknown["declared_no_controllers"])
        self.assertFalse(unknown["is_complete"])
        self.assertEqual(unknown["levels"], {})
        self.assertIn("statement:psc-exists-but-not-identified", unknown["warnings"])
        conflict = p.lookup(graph, "10319933", day, stats)
        self.assertFalse(conflict["declared_no_controllers"])
        self.assertFalse(conflict["is_complete"])
        self.assertIn("conflicting_no_controller_statement", conflict["warnings"])
        self.assertTrue(conflict["levels"]["0"])
        result = p.lookup(graph, "13985873", day, stats)
        self.assertEqual(result["company_number"], "13985873")
        self.assertEqual(
            {
                level: [x["registered_company_number"] for x in entries]
                for level, entries in result["levels"].items()
            },
            {"0": ["13985873"], "1": ["08657440"], "2": ["17221316"]},
        )
        self.assertEqual(
            {
                level: [x["registration"].split("/")[2] for x in entries]
                for level, entries in result["levels"].items()
            },
            {"0": ["13985873"], "1": ["08657440"], "2": ["17221316"]},
        )
        deep = p.lookup(graph, "02401056", day, stats)
        self.assertIn(
            "OC302604", [x["registration"].split("/")[2] for x in deep["levels"]["19"]]
        )
        expected = {
            (c, ref)
            for ref, (c, d) in records.items()
            if d["kind"] == "individual-beneficial-owner" and "ceased_on" not in d
        }
        self.assertEqual(len(expected), 55)
        self.assertEqual(len({c for c, _ in expected}), 41)
        actual = {
            (c, x["registration"])
            for c in graph
            if c.startswith("OE")
            for x in p.lookup(graph, c, day, stats)["levels"].get("0", [])
            if x["type"] == "individual-beneficial-owner"
        }
        self.assertEqual(actual, expected)
