"""Write the serving dataset: a JSON-lines file, and optionally a Postgres table (spec section 6).

The API reads one row by primary key:

    SELECT payload FROM company_psc WHERE company_number = %s;

The Postgres load builds a new table and swaps it in within a single transaction, so readers see
either the previous complete snapshot or the new complete one, never a partial load. A failed
run leaves the previous table untouched.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from pathlib import Path

log = logging.getLogger(__name__)

TABLE = "company_psc"
NEW_TABLE = f"{TABLE}_new"


def write_jsonl(records: Iterable[dict], path: Path) -> int:
    """Write one record per line, atomically: write to a temp file, then rename over the target."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    count = 0
    with tmp.open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
            fh.write("\n")
            count += 1
    tmp.replace(path)
    return count


def load_postgres(jsonl_path: Path, database_url: str, snapshot_date: str) -> int:
    """Replace the company_psc table with the contents of jsonl_path. Returns rows loaded."""
    import psycopg  # imported here so file-only runs don't need a database driver
    from psycopg import sql

    with psycopg.connect(database_url) as conn:  # one transaction; commits on success
        conn.execute(f"DROP TABLE IF EXISTS {NEW_TABLE}")
        conn.execute(
            f"""CREATE TABLE {NEW_TABLE} (
                    company_number text NOT NULL,
                    snapshot_date  date NOT NULL,
                    payload        jsonb NOT NULL
                )"""
        )
        with conn.cursor() as cur:
            with cur.copy(
                f"COPY {NEW_TABLE} (company_number, snapshot_date, payload) FROM STDIN"
            ) as copy:
                with jsonl_path.open(encoding="utf-8") as fh:
                    for line in fh:
                        record = json.loads(line)
                        copy.write_row((record["company_number"], snapshot_date, line.rstrip("\n")))
            # Index after loading: faster than maintaining it row by row.
            cur.execute(
                f"ALTER TABLE {NEW_TABLE} "
                f"ADD CONSTRAINT {NEW_TABLE}_pkey PRIMARY KEY (company_number)"
            )
            cur.execute(f"SELECT count(*) FROM {NEW_TABLE}")
            rows = cur.fetchone()[0]
            if rows == 0:
                raise RuntimeError("refusing to replace company_psc with an empty table")

            cur.execute(f"DROP TABLE IF EXISTS {TABLE}")
            cur.execute(f"ALTER TABLE {NEW_TABLE} RENAME TO {TABLE}")
            cur.execute(f"ALTER TABLE {TABLE} RENAME CONSTRAINT {NEW_TABLE}_pkey TO {TABLE}_pkey")
            comment = f"PSC by control level; snapshot {snapshot_date}; built by psc_pipeline"
            # COMMENT can't take bound parameters, so compose a safely quoted literal.
            cur.execute(
                sql.SQL("COMMENT ON TABLE {} IS {}").format(
                    sql.Identifier(TABLE), sql.Literal(comment)
                )
            )
    log.info("loaded %d rows into %s (snapshot %s)", rows, TABLE, snapshot_date)
    return rows
