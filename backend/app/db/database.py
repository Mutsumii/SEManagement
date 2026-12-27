"""SQLite connection, transaction and initialization (member 4)."""
from contextlib import contextmanager
from pathlib import Path
import os
import sqlite3

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB = ROOT / "data" / "g02.db"

def db_path():
    return Path(os.environ.get("G02_DB_PATH", DEFAULT_DB))

@contextmanager
def connect(path=None, *, write=False):
    path = Path(path or db_path())
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        else:
            conn.execute("PRAGMA query_only = ON")
            conn.execute("BEGIN")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()

def initialize(path=None):
    with connect(path, write=True) as conn:
        had_published_entity_evidence = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='published_entity_evidence'"
            ).fetchone()
        )
        for statement in Path(__file__).with_name("schema.sql").read_text(encoding="utf-8").split(";"):
            if statement.strip():
                conn.execute(statement)
        if not had_published_entity_evidence:
            # One-time upgrade for databases published before entity-level
            # evidence bindings existed. Fresh databases have no rows here;
            # later versions of direct evidence are bound only by publish().
            conn.execute(
                """INSERT OR IGNORE INTO published_entity_evidence
                   (entity_id,entity_version,evidence_id)
                   SELECT p.entity_id,p.version,v.evidence_id
                   FROM published_snapshots p
                   JOIN evidence v ON v.entity_id=p.entity_id
                   WHERE v.attribute_id IS NULL"""
            )
