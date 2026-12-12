"""Load: idempotently upsert transformed tables into PostgreSQL.

Running the pipeline twice never creates duplicates: entity tables use
INSERT ... ON CONFLICT DO UPDATE, and link tables are replaced per movie,
all inside a single transaction (it all succeeds or nothing changes).
"""
import logging
from pathlib import Path

import pandas as pd
import psycopg2
from psycopg2.extras import execute_values

from src.config import DATABASE_URL, PROJECT_ROOT

log = logging.getLogger(__name__)
SCHEMA_FILE = PROJECT_ROOT / "sql" / "schema.sql"


def _to_python(v):
    """Convert pandas/numpy values (NaN, NA, int64...) into types psycopg2 understands."""
    if v is None or isinstance(v, (str, bytes)):
        return v
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v.item() if hasattr(v, "item") else v


def _records(df: pd.DataFrame) -> list[tuple]:
    return [tuple(_to_python(v) for v in row) for row in df.itertuples(index=False, name=None)]


def upsert(cur, table: str, df: pd.DataFrame, conflict_cols: list[str], extra_set: str | None = None) -> int:
    if df.empty:
        return 0
    cols = list(df.columns)
    updates = [f"{c} = EXCLUDED.{c}" for c in cols if c not in conflict_cols]
    if extra_set:
        updates.append(extra_set)
    action = f"DO UPDATE SET {', '.join(updates)}" if updates else "DO NOTHING"
    sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES %s "
           f"ON CONFLICT ({', '.join(conflict_cols)}) {action}")
    execute_values(cur, sql, _records(df), page_size=500)
    return len(df)


def load(tables: dict[str, pd.DataFrame], database_url: str = DATABASE_URL) -> dict[str, int]:
    conn = psycopg2.connect(database_url)
    try:
        with conn, conn.cursor() as cur:  # one transaction
            cur.execute(Path(SCHEMA_FILE).read_text())
            counts = {
                "genres": upsert(cur, "genres", tables["genres"], ["genre_id"]),
                "people": upsert(cur, "people", tables["people"], ["person_id"]),
                "movies": upsert(cur, "movies", tables["movies"], ["movie_id"], extra_set="updated_at = now()"),
            }
            movie_ids = [int(x) for x in tables["movies"]["movie_id"]]
            cur.execute("DELETE FROM movie_genres WHERE movie_id = ANY(%s)", (movie_ids,))
            cur.execute("DELETE FROM movie_cast WHERE movie_id = ANY(%s)", (movie_ids,))
            counts["movie_genres"] = upsert(cur, "movie_genres", tables["movie_genres"], ["movie_id", "genre_id"])
            counts["movie_cast"] = upsert(cur, "movie_cast", tables["movie_cast"], ["credit_id"])
            cur.execute("REFRESH MATERIALIZED VIEW genre_stats")
        log.info("Loaded rows: %s", counts)
        return counts
    finally:
        conn.close()
