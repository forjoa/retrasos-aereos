"""Carga los retrasos ATFM de llegada de Eurocontrol en un modelo de objetos en DuckDB.

Objetos:
  airport          un aeropuerto (ICAO, nombre, país)
  delay_cause      código de causa ATFM de Eurocontrol
  airport_day      llegadas y retraso total de un aeropuerto en un día
  airport_day_cause  minutos de retraso de un aeropuerto-día atribuidos a una causa
"""
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
DB = ROOT / "data" / "retrasos.duckdb"

# Códigos de causa ATFM de Eurocontrol (columnas DLY_APT_ARR_<código>_1)
CAUSES = {
    "A": ("Accidente / incidente", "otros"),
    "C": ("Capacidad ATC", "ATC"),
    "D": ("Deshielo", "meteorología"),
    "E": ("Equipamiento no ATC", "aeropuerto"),
    "G": ("Capacidad del aeropuerto", "aeropuerto"),
    "I": ("Huelga ATC", "ATC"),
    "M": ("Gestión del espacio aéreo", "ATC"),
    "N": ("Huelga no ATC", "otros"),
    "O": ("Otras", "otros"),
    "P": ("Evento especial", "otros"),
    "R": ("Rutas ATC", "ATC"),
    "S": ("Personal ATC", "ATC"),
    "T": ("Equipamiento ATC", "ATC"),
    "V": ("Medioambiental", "aeropuerto"),
    "W": ("Meteorología", "meteorología"),
    "NA": ("Sin especificar", "otros"),
}


def _decode(line: bytes) -> str:
    try:
        return line.decode("utf-8")
    except UnicodeDecodeError:
        return line.decode("latin-1")


YEARS = (2024, 2025)
URL = "https://www.eurocontrol.int/performance/data/download/csv/apt_dly_{}.csv.bz2"


def download() -> None:
    import urllib.request
    RAW.mkdir(parents=True, exist_ok=True)
    for y in YEARS:
        f = RAW / f"apt_dly_{y}.csv.bz2"
        if not f.exists():
            print(f"descargando {f.name}")
            urllib.request.urlretrieve(URL.format(y), f)


def main() -> None:
    download()
    files = sorted(RAW.glob("apt_dly_*.csv.bz2"))
    if not files:
        sys.exit(f"No hay ficheros en {RAW}")
    con = duckdb.connect(str(DB))
    # bz2 no lo lee DuckDB directamente: descomprimimos a CSV temporales
    import bz2
    csvs = []
    for f in files:
        out = f.with_suffix("")
        if not out.exists():
            # Eurocontrol mezcla líneas en UTF-8 y en Latin-1: decodificamos línea a línea
            out.write_text("".join(map(_decode, bz2.decompress(f.read_bytes()).splitlines(keepends=True))),
                           encoding="utf-8")
        csvs.append(str(out))

    con.execute(f"""
        CREATE OR REPLACE TABLE raw_apt_dly AS
        SELECT * FROM read_csv({csvs}, header=true, union_by_name=true,
                               types={{'FLT_DATE':'VARCHAR'}})
    """)

    con.execute("""
        CREATE OR REPLACE TABLE airport AS
        SELECT APT_ICAO AS icao, any_value(APT_NAME) AS name, any_value(STATE_NAME) AS country
        FROM raw_apt_dly GROUP BY APT_ICAO
    """)

    con.execute("CREATE OR REPLACE TABLE delay_cause (code VARCHAR PRIMARY KEY, name VARCHAR, family VARCHAR)")
    con.executemany("INSERT INTO delay_cause VALUES (?, ?, ?)",
                    [(c, n, fam) for c, (n, fam) in CAUSES.items()])

    con.execute("""
        CREATE OR REPLACE TABLE airport_day AS
        SELECT APT_ICAO AS icao,
               CAST(substr(FLT_DATE, 1, 10) AS DATE) AS day,
               coalesce(FLT_ARR_1, 0) AS arrivals,
               coalesce(DLY_APT_ARR_1, 0) AS delay_min,
               coalesce(FLT_ARR_1_DLY, 0) AS delayed_flights,
               coalesce(FLT_ARR_1_DLY_15, 0) AS delayed_15_flights
        FROM raw_apt_dly
    """)

    cols = ", ".join(f"DLY_APT_ARR_{c}_1" for c in CAUSES)
    con.execute(f"""
        CREATE OR REPLACE TABLE airport_day_cause AS
        SELECT icao, day, regexp_extract(col, 'DLY_APT_ARR_(.*)_1', 1) AS code, minutes
        FROM (
            SELECT APT_ICAO AS icao, CAST(substr(FLT_DATE, 1, 10) AS DATE) AS day, {cols}
            FROM raw_apt_dly
        ) UNPIVOT (minutes FOR col IN ({cols}))
        WHERE minutes > 0
    """)

    # Comprobación de calidad: la suma por causas debe cuadrar con el total
    bad = con.execute("""
        SELECT count(*) FROM airport_day d
        LEFT JOIN (SELECT icao, day, sum(minutes) m FROM airport_day_cause GROUP BY ALL) c
          USING (icao, day)
        WHERE abs(d.delay_min - coalesce(c.m, 0)) > 1
    """).fetchone()[0]
    con.execute("DROP TABLE raw_apt_dly")
    con.execute((ROOT / "src" / "model.sql").read_text())

    for t in ("airport", "delay_cause", "airport_day", "airport_day_cause", "airport_profile", "incident"):
        print(f"{t:18} {con.execute(f'SELECT count(*) FROM {t}').fetchone()[0]:>8} filas")
    print(f"días cuyo desglose por causas no cuadra con el total: {bad}")


if __name__ == "__main__":
    main()
