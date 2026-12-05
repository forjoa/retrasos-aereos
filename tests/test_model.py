"""Tests del modelo en DuckDB. Usan una copia de la base de datos.

Ejecutar: .venv/bin/python -m unittest discover tests
"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp()) / "test.duckdb"
shutil.copy(ROOT / "data" / "retrasos.duckdb", tmp)
import duckdb  # noqa: E402

_con = duckdb.connect(str(tmp), read_only=True)


def rows(sql):
    cur = _con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


class Modelo(unittest.TestCase):
    def test_causas_cuadran_con_total(self):
        bad = rows("""SELECT count(*) AS n FROM airport_day d
            LEFT JOIN (SELECT icao, day, sum(minutes) m FROM airport_day_cause GROUP BY ALL) c USING (icao, day)
            WHERE abs(d.delay_min - coalesce(c.m, 0)) > 1""")[0]["n"]
        self.assertEqual(bad, 0)

    def test_un_registro_por_aeropuerto_y_dia(self):
        dup = rows("SELECT count(*) - count(DISTINCT (icao, day)) AS n FROM airport_day")[0]["n"]
        self.assertEqual(dup, 0)

    def test_clasificacion(self):
        tipos = {a["icao"]: a["problem_type"] for a in rows("SELECT icao, problem_type FROM airport_profile")}
        self.assertEqual(tipos["LEPA"], "agudo")
        self.assertEqual(tipos["GCLP"], "crónico")

    def test_dos_anos_completos(self):
        n = rows("SELECT count(DISTINCT strftime(day, '%Y-%m')) AS n FROM airport_day WHERE icao = 'LEPA'")[0]["n"]
        self.assertEqual(n, 24)


if __name__ == "__main__":
    unittest.main()
