"""Opt in with PSC_TEST_POSTGRES=1 and PG* pointing to a disposable database."""

import gzip
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import psc_pipeline as p
from test_pipeline import person


@unittest.skipUnless(os.getenv("PSC_TEST_POSTGRES") == "1", "requires PostgreSQL")
class PublicationTests(unittest.TestCase):
    def setUp(self):
        import psycopg

        self.db = psycopg.connect(autocommit=True, connect_timeout=10)
        self.addCleanup(self.db.close)
        schema = "test_" + uuid4().hex
        self.db.execute(f"CREATE SCHEMA {schema}")
        self.addCleanup(self.db.execute, f"DROP SCHEMA {schema} CASCADE")
        self.db.execute(f"SET search_path TO {schema}")

    def load(self, day, name="Sam", total=1):
        row = {
            "company_number": "00000001",
            "data": person(name, links={"self": "/company/00000001/a"}),
        }
        footer = {
            "data": {
                "kind": p.TOTALS,
                "generated_at": day,
                "persons_of_significant_control_count": total,
                "statements_count": 0,
                "exemptions_count": 0,
            }
        }
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.gz"
            with gzip.open(path, "wt") as out:
                for item in (row, row, footer):
                    print(json.dumps(item), file=out)
            p.publish(self.db, path)

    def current(self):
        return self.db.execute("SELECT response FROM psc").fetchall()

    def test_replay_and_newer_snapshot(self):
        self.load("2026-10-29")
        before = self.current()
        self.load("2026-10-29")
        self.assertEqual(self.current(), before)
        self.load("2026-11-05", "Bo")
        self.assertEqual(self.current()[0][0]["as_of"], "2026-11-05")
        self.assertEqual(
            self.db.execute("""
            SELECT count(*) FROM pipeline_runs WHERE status='published'
            AND finished_at >= started_at AND published_rows=1
            AND counts->>'duplicates'='1' AND counts->>'source_records'='1'
        """).fetchone(),
            (3,),
        )

    def test_older_snapshot_preserves_current_data(self):
        self.load("2026-11-05")
        before = self.current()
        with self.assertRaisesRegex(ValueError, "older than published"):
            self.load("2026-10-29")
        self.assertEqual(self.current(), before)
        self.assertEqual(
            self.db.execute("""
            SELECT snapshot_date::text, failure, published_rows FROM pipeline_runs
            WHERE status='failed' AND finished_at IS NOT NULL
        """).fetchall(),
            [("2026-10-29", "older_snapshot: ValueError", 0)],
        )

    def test_upgrade_checks_existing_rows_without_history(self):
        self.db.execute(
            "CREATE TABLE psc (company_number text PRIMARY KEY, response jsonb NOT NULL)"
        )
        self.db.execute(
            """INSERT INTO psc VALUES ('00000001', '{"as_of":"2026-11-05"}')"""
        )
        with self.assertRaisesRegex(ValueError, "older than published"):
            self.load("2026-10-29")
        self.assertEqual(self.current(), [({"as_of": "2026-11-05"},)])

    def test_validation_failure_is_audited(self):
        with self.assertRaisesRegex(ValueError, "Unreconciled"):
            self.load("2026-10-29", total=2)
        self.assertEqual(
            self.db.execute("""
            SELECT status, failure, counts->>'lines', published_rows FROM pipeline_runs
        """).fetchone(),
            ("failed", "read: ValueError", "3", 0),
        )

    def test_copy_failure_rolls_back_and_does_not_advance_date(self):
        from psycopg.errors import CheckViolation

        self.load("2026-10-29")
        before = self.current()
        self.db.execute(
            """ALTER TABLE psc ADD CHECK (response->>'as_of' <> '2026-11-12')"""
        )
        with self.assertRaises(CheckViolation):
            self.load("2026-11-12", "Private Name")
        self.assertEqual(self.current(), before)
        self.assertEqual(
            self.db.execute("""
            SELECT failure, published_rows FROM pipeline_runs WHERE status='failed'
        """).fetchall(),
            [("publish: CheckViolation", 0)],
        )
        self.load("2026-11-05")
