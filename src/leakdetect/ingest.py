"""Workstream A: Ingestion. Load the raw BattLeDIM CSVs into PostgreSQL.

Owner: TBD

To do:
  * Parse the wide SCADA CSVs (Timestamp + one column per sensor). Check the
    delimiter/decimal format on first load; don't assume.
  * Melt to long format and populate `sensors` and `readings` (db/schema.sql).
  * Parse data/raw/battledim/leaks_2018.yaml + leaks_2019.yaml into `leak_events`
    (merge duplicates: leaks carried over from 2018 appear in both files).
  * Bulk-load with COPY (psycopg `cursor.copy`) and compare against
    pandas.to_sql. Record rows/s for the report (an ingestion-throughput result).
"""


def load_scada(year: int) -> None:
    raise NotImplementedError


def load_leak_events() -> None:
    raise NotImplementedError
