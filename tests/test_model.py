"""Tests del modelo y de las acciones. Usan una copia de la base de datos.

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
os.environ["RETRASOS_DB"] = str(tmp)
sys.path.insert(0, str(ROOT / "src"))
import server  # noqa: E402


class Modelo(unittest.TestCase):
    def test_causas_cuadran_con_total(self):
        bad = server.rows("""SELECT count(*) AS n FROM airport_day d
            LEFT JOIN (SELECT icao, day, sum(minutes) m FROM airport_day_cause GROUP BY ALL) c USING (icao, day)
            WHERE abs(d.delay_min - coalesce(c.m, 0)) > 1""")[0]["n"]
        self.assertEqual(bad, 0)

    def test_un_registro_por_aeropuerto_y_dia(self):
        dup = server.rows("SELECT count(*) - count(DISTINCT (icao, day)) AS n FROM airport_day")[0]["n"]
        self.assertEqual(dup, 0)

    def test_clasificacion(self):
        tipos = {a["icao"]: a["problem_type"] for a in server.airports({})}
        self.assertEqual(tipos["LEPA"], "agudo")
        self.assertEqual(tipos["GCLP"], "crónico")

    def test_detalle(self):
        d = server.airport("LEPA")
        self.assertEqual(len(d["months"]), 24)
        self.assertEqual(len(d["worst_days"]), 15)
        self.assertIsNone(server.airport("XXXX"))


class Acciones(unittest.TestCase):
    def test_abrir_y_cerrar_incidencia(self):
        ok = {"icao": "LEBL", "day": "2024-09-03", "root_cause": "meteorología", "note": "x"}
        self.assertEqual(server.open_incident({**ok, "icao": "lebl"})[0], 400)
        self.assertEqual(server.open_incident({**ok, "root_cause": "magia"})[0], 400)
        self.assertEqual(server.open_incident({**ok, "day": "1999-01-01"})[0], 404)
        code, inc = server.open_incident(ok)
        self.assertEqual(code, 201)
        self.assertEqual(server.open_incident(ok)[0], 409)
        code, closed = server.close_incident(inc["id"])
        self.assertEqual((code, closed["status"]), (200, "cerrada"))
        self.assertEqual(server.close_incident(999999)[0], 404)


if __name__ == "__main__":
    unittest.main()
