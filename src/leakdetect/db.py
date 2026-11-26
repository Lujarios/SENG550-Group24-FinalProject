"""PostgreSQL connection helpers.

Usage:
    python -m leakdetect.db            # test the connection
    python -m leakdetect.db --init     # also create tables from db/schema.sql
"""

import argparse
import os

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL

from leakdetect.config import REPO_ROOT, SCHEMA_FILE


def get_engine() -> Engine:
    """Build a SQLAlchemy engine from the DB_* variables in .env."""
    load_dotenv(REPO_ROOT / ".env")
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", action="store_true", help="create tables from db/schema.sql")
    args = parser.parse_args()

    engine = get_engine()
    with engine.connect() as conn:
        name, version = conn.execute(text("SELECT current_database(), version()")).one()
    print(f"Connected to '{name}' ({version.split(',')[0]})")

    if args.init:
        init_schema(engine)
        print("Schema created / verified.")


if __name__ == "__main__":
    main()
