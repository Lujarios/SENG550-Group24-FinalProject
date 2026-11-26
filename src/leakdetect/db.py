"""PostgreSQL connection helpers.

Usage:
    python -m leakdetect.db            # test the connection
    python -m leakdetect.db --init     # also create tables from db/schema.sql
    python -m leakdetect.db --reset    # DROP all project tables, then recreate them
"""

import argparse
import os

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

from leakdetect.config import REPO_ROOT, SCHEMA_FILE

# Drop order respects foreign keys (children first).
PROJECT_TABLES = [
    "alarm_episodes", "alarms", "detection_runs", "leak_flows", "leak_events",
    "readings", "sensors", "network_links", "network_nodes",
]


def get_engine() -> Engine:
    """Build a SQLAlchemy engine from the DB_* variables in .env.

    If DATABASE_URL is set it wins (used for a throwaway test database, e.g.
    'postgresql+psycopg://postgres@/postgres?host=/path/to/socket').
    """
    load_dotenv(REPO_ROOT / ".env")
    if os.getenv("DATABASE_URL"):
        return create_engine(os.environ["DATABASE_URL"])
    url = URL.create(
        drivername="postgresql+psycopg",
        username=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "5432")),
        database=os.getenv("DB_NAME"),
    )
    return create_engine(url)


def init_schema(engine: Engine) -> None:
    """Create all tables and indexes (idempotent)."""
    sql = SCHEMA_FILE.read_text(encoding="utf-8")
    with engine.begin() as conn:
        conn.exec_driver_sql(sql)


def reset_schema(engine: Engine) -> None:
    """Drop every project table and recreate the schema (deletes all data)."""
    with engine.begin() as conn:
        for table in PROJECT_TABLES:
            conn.exec_driver_sql(f"DROP TABLE IF EXISTS {table} CASCADE")
    init_schema(engine)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--init", action="store_true", help="create tables from db/schema.sql")
    parser.add_argument("--reset", action="store_true", help="drop all project tables, then recreate them")
    args = parser.parse_args()

    engine = get_engine()
    with engine.connect() as conn:
        name, version = conn.execute(text("SELECT current_database(), version()")).one()
    print(f"Connected to '{name}' ({version.split(',')[0]})")

    if args.reset:
        reset_schema(engine)
        print("All project tables dropped and recreated.")
    elif args.init:
        init_schema(engine)
        print("Schema created / verified.")


if __name__ == "__main__":
    main()
