import gzip
import json
import unittest
from collections import Counter
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import psc_pipeline as p

DAY = date(2026, 10, 29)


def person(name, **extra):
    return dict(kind=p.PERSON, notified_on="2020-01-01", name=name, **extra)


def owner(number, country="England", **extra):
    return dict(
        kind=p.CORPORATE,
        notified_on="2020-01-01",
        identification={"registration_number": number, "country_registered": country},
        **extra,
    )


class GraphTests(unittest.TestCase):
    def resolve(self, rows):
        stats = Counter()
        graph = p.build_graph({str(i): row for i, row in enumerate(rows)}, DAY, stats)
        return p.lookup(graph, rows[0][0], DAY, stats)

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
            {"0": ["Ada"], "1": ["Bo"], "2": ["Cy"]},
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


class InputTests(unittest.TestCase):
    def read(self, *rows):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "in.gz"
            with gzip.open(path, "wt") as out:
                for row in rows:
                    print(json.dumps(row), file=out)
            return p.read_snapshot(path, Counter())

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
        day, records = p.read_snapshot(p.SNAPSHOT, stats)
        self.assertEqual(day, DAY)
        self.assertEqual(
            (stats["malformed"], stats["duplicates"], stats["fixed_company"]),
            (3, 476, 715),
        )
        graph = p.build_graph(records, day, stats)
        self.assertEqual(len(graph), 29125)
        result = p.lookup(graph, "13985873", day, stats)
        self.assertEqual(
            [v[0]["registration"].split("/")[2] for v in result["levels"].values()],
            ["13985873", "08657440", "17221316"],
        )
        self.assertEqual([len(v) for v in result["levels"].values()], [1, 1, 1])
