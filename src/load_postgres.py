"""Publica el modelo de DuckDB en Postgres (Neon), donde lo sirve la API.

DuckDB hace la limpieza y la transformación (analítico, local). Postgres sirve los datos
y guarda las incidencias (transaccional). La tabla incident nunca se borra aquí.

Uso: DATABASE_URL en .env, después  .venv/bin/python src/load_postgres.py
"""
import os
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
DROP TABLE IF EXISTS airport_day_cause, airport_day, airport_profile, delay_cause, airport CASCADE;
CREATE TABLE airport (icao text PRIMARY KEY, name text NOT NULL, country text NOT NULL);
CREATE TABLE delay_cause (code text PRIMARY KEY, name text NOT NULL, family text NOT NULL);
CREATE TABLE airport_day (
  icao text NOT NULL REFERENCES airport, day date NOT NULL, arrivals int NOT NULL, delay_min int NOT NULL,
  delayed_flights int NOT NULL, delayed_15_flights int NOT NULL, PRIMARY KEY (icao, day));
CREATE TABLE airport_day_cause (
  icao text NOT NULL, day date NOT NULL, code text NOT NULL REFERENCES delay_cause, minutes int NOT NULL,
  PRIMARY KEY (icao, day, code), FOREIGN KEY (icao, day) REFERENCES airport_day);
CREATE TABLE airport_profile (
  icao text PRIMARY KEY REFERENCES airport, name text, country text, arrivals int, delay_min int,
  days_with_delay int, days int, min_per_arrival real, pct_top10_days real, pct_weather real,
  pct_capacity real, problem_type text);
CREATE TABLE IF NOT EXISTS incident (
  id serial PRIMARY KEY, icao text NOT NULL, day date NOT NULL, root_cause text NOT NULL, note text,
  status text NOT NULL DEFAULT 'abierta', created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (icao, day));
"""
TABLES = ["airport", "delay_cause", "airport_day", "airport_day_cause", "airport_profile"]


def env_url() -> str:
    if url := os.environ.get("DATABASE_URL"):
        return url
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("DATABASE_URL="):
            return line.split("=", 1)[1]
    raise SystemExit("Falta DATABASE_URL")


def main() -> None:
    con = duckdb.connect(str(ROOT / "data" / "retrasos.duckdb"))
    con.execute("INSTALL postgres; LOAD postgres;")
    con.execute("ATTACH ? AS pg (TYPE postgres)", [env_url()])
    for stmt in filter(str.strip, SCHEMA.split(";")):
        con.execute("CALL postgres_execute('pg', ?)", [stmt])
    for t in TABLES:
        con.execute(f"INSERT INTO pg.public.{t} SELECT * FROM {t}")
        n = con.execute(f"SELECT count(*) FROM pg.public.{t}").fetchone()[0]
        print(f"{t:18} {n:>8} filas en Postgres")


if __name__ == "__main__":
    main()
