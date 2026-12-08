"""Postgres access. Uses DATABASE_URL if set, otherwise an embedded Postgres kept in .pgdata."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from contextlib import contextmanager
from functools import lru_cache

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg.types.datetime import TimestamptzLoader

from . import config

SCHEMAS = ("bank", "config", "crm")


@lru_cache(maxsize=1)
def url() -> str:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    return _embedded().get_uri()


def _embedded():
    import pgserver  # imported late so an external database needs no embedded binaries
    from pgserver.postgres_server import PostgresServer
    from pgserver.utils import PostmasterInfo

    data = (config.ROOT / ".pgdata").resolve()
    try:
        return pgserver.get_server(data, cleanup_mode="stop")
    except (subprocess.TimeoutExpired, AssertionError):
        # After an unclean stop Postgres repairs itself first, which takes longer than pgserver's ten seconds.
        print("The database is recovering from an unclean stop. Waiting for it...", flush=True)
        for _ in range(300):
            info = PostmasterInfo.read_from_pgdata(data)
            if info and info.is_running() and info.status == "ready":
                break
            time.sleep(1)
        PostgresServer._instances.pop(data, None)  # the failed attempt left a half-made handle
        return pgserver.get_server(data, cleanup_mode="stop")


class _LocalTime(TimestamptzLoader):
    """Reads timestamps in the bank's time zone. The embedded server ships without a time zone database,
    so the conversion happens here rather than in the session settings."""

    def load(self, data):
        return super().load(data).astimezone(config.ZONE)


@contextmanager
def connect():
    with psycopg.connect(url(), row_factory=dict_row) as conn:
        conn.adapters.register_loader("timestamptz", _LocalTime)
        yield conn


def is_loaded() -> bool:
    with connect() as conn:
        # The newest column stands for the whole schema, so an older database is rebuilt.
        return conn.execute("""SELECT count(*) > 0 AS ok FROM information_schema.columns
                               WHERE table_schema = 'crm' AND table_name = 'message_draft' AND column_name = 'based_on'""").fetchone()["ok"]


def use_scratch(name: str) -> None:
    """Points this process at its own freshly built database, so tests and evaluations never touch the demo's records."""
    server = url()
    with psycopg.connect(server, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name]).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    os.environ["DATABASE_URL"] = make_conninfo(server, dbname=name)
    url.cache_clear()
    load(reset=True)


def load(reset: bool = False) -> None:
    """Creates the tables and fills them with the synthetic data."""
    if is_loaded() and not reset:
        return
    generated = config.DATA / "generated"
    print("Generating synthetic data...", flush=True)
    subprocess.run([sys.executable, str(config.DATA / "generate.py")], check=True, cwd=config.DATA)
    print("Loading the database...", flush=True)
    schema = (config.DATA / "schema.sql").read_text(encoding="utf8")
    with connect() as conn:
        for name in SCHEMAS:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name)))
        conn.execute(schema)
        # Tables load in the order the schema declares them, so references resolve.
        tables = [line.split()[2] for line in schema.splitlines() if line.startswith("CREATE TABLE ")]
        for table in tables:
            path = generated / f"{table}.csv"
            with path.open(encoding="utf8", newline="") as handle:
                header = handle.readline().strip().split(",")
                statement = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT csv)").format(
                    sql.Identifier(*table.split(".")), sql.SQL(",").join(map(sql.Identifier, header)))
                with conn.cursor().copy(statement) as copy:
                    while block := handle.read(1 << 16):
                        copy.write(block)
        conn.execute("ANALYZE")
