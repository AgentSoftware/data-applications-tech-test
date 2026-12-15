import gzip
import json
import os

import pytest

from psc_pipeline.output import TABLE, load_postgres, write_jsonl
from psc_pipeline.pipeline import run

from .conftest import corporate, individual, lines, trailer

TEST_DB = os.environ.get("PSC_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not TEST_DB, reason="set PSC_TEST_DATABASE_URL to run Postgres tests")


def test_write_jsonl_one_record_per_line(tmp_path):
    path = tmp_path / "out" / "company_psc.jsonl"
    n = write_jsonl(iter([{"company_number": "A", "x": "é"}, {"company_number": "B"}]), path)
    assert n == 2
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows == [{"company_number": "A", "x": "é"}, {"company_number": "B"}]
    assert not path.with_suffix(".jsonl.tmp").exists()


def test_write_jsonl_leaves_previous_file_if_generation_fails(tmp_path):
    path = tmp_path / "company_psc.jsonl"
    path.write_text('{"company_number": "OLD"}\n')

    def broken():
        yield {"company_number": "NEW"}
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        write_jsonl(broken(), path)
    assert path.read_text() == '{"company_number": "OLD"}\n'


def snapshot_file(tmp_path, *objs):
    path = tmp_path / "psc-snapshot-2026-10-29.txt.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.write("\n".join(lines(*objs)) + "\n")
    return path


def test_run_writes_one_record_per_company(tmp_path):
    src = snapshot_file(
        tmp_path,
        individual("ZZ000001", name="Ada"),
        corporate("ZZ000001", reg="ZZ000002"),
        individual("ZZ000002", name="Bo"),
        trailer(),
    )
    result = run(src, tmp_path / "out")
    rows = {
        r["company_number"]: r for r in map(json.loads, result.output_file.read_text().splitlines())
    }
    assert set(rows) == {"ZZ000001", "ZZ000002"}
    assert [lv["level"] for lv in rows["ZZ000001"]["levels"]] == [0, 1]
    assert result.rows_loaded is None and result.snapshot_date == "2026-10-29"


# --- Postgres -------------------------------------------------------------------------------


@pytest.fixture
def db():
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(TEST_DB, autocommit=True) as conn:
        conn.execute(f"DROP TABLE IF EXISTS {TABLE}, {TABLE}_new")
        yield conn
        conn.execute(f"DROP TABLE IF EXISTS {TABLE}, {TABLE}_new")


def jsonl(tmp_path, records, name="out.jsonl"):
    path = tmp_path / name
    write_jsonl(iter(records), path)
    return path


@needs_db
def test_load_and_lookup_by_primary_key(db, tmp_path):
    record = {"company_number": "ZZ000001", "levels": [{"level": 0, "persons": [{"name": "Ada"}]}]}
    rows = load_postgres(jsonl(tmp_path, [record]), TEST_DB, "2026-10-29")
    assert rows == 1
    payload, snap = db.execute(
        f"SELECT payload, snapshot_date::text FROM {TABLE} WHERE company_number = %s",
        ("ZZ000001",),
    ).fetchone()
    assert payload == record and snap == "2026-10-29"
    pk = db.execute(
        "SELECT conname FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'p'",
        (TABLE,),
    ).fetchone()
    assert pk == (f"{TABLE}_pkey",)


@needs_db
def test_reload_replaces_the_whole_table(db, tmp_path):
    load_postgres(
        jsonl(tmp_path, [{"company_number": "A"}, {"company_number": "B"}]), TEST_DB, "2026-10-22"
    )
    load_postgres(jsonl(tmp_path, [{"company_number": "B", "new": True}]), TEST_DB, "2026-10-29")
    rows = db.execute(
        f"SELECT company_number, payload, snapshot_date::text FROM {TABLE}"
    ).fetchall()
    assert rows == [("B", {"company_number": "B", "new": True}, "2026-10-29")]


@needs_db
def test_failed_load_keeps_the_previous_table(db, tmp_path):
    import psycopg

    load_postgres(jsonl(tmp_path, [{"company_number": "A"}]), TEST_DB, "2026-10-22")
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"company_number": "B"}\n{"company_number": "B"}\n')  # duplicate key
    with pytest.raises(psycopg.errors.UniqueViolation):
        load_postgres(bad, TEST_DB, "2026-10-29")
    assert db.execute(f"SELECT company_number FROM {TABLE}").fetchall() == [("A",)]
    assert db.execute("SELECT to_regclass(%s)", (f"{TABLE}_new",)).fetchone() == (None,)


@needs_db
def test_empty_output_never_replaces_the_table(db, tmp_path):
    load_postgres(jsonl(tmp_path, [{"company_number": "A"}]), TEST_DB, "2026-10-22")
    with pytest.raises(RuntimeError, match="empty"):
        load_postgres(jsonl(tmp_path, [], name="empty.jsonl"), TEST_DB, "2026-10-29")
    assert db.execute(f"SELECT count(*) FROM {TABLE}").fetchone() == (1,)
