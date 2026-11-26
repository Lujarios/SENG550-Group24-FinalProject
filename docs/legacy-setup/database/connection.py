import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

load_dotenv()

database_url = URL.create(
    drivername="postgresql+psycopg",
    username=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "5432")),
    database=os.getenv("DB_NAME"),
)

engine = create_engine(database_url)

try:
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT current_database(), version();")
        )
        database_name, version = result.fetchone()

        print("PostgreSQL connection successful!")
        print(f"Connected database: {database_name}")
        print(f"Server version: {version.split(',')[0]}")

except Exception as error:
    print(f"Database connection failed: {error}")
