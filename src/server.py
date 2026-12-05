"""API y servidor de la app. Solo librería estándar + DuckDB.

GET  /api/airports?country=Spain&min_arrivals=20000   perfiles de aeropuerto
GET  /api/airports/<ICAO>                             detalle: meses, causas, peores días
GET  /api/incidents                                   incidencias abiertas por analistas
POST /api/incidents   {icao, day, root_cause, note}   acción: abrir incidencia
POST /api/incidents/<id>/close                        acción: cerrar incidencia
Todo lo demás se sirve desde app/dist.
"""
import json
import os
import re
import sys
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import duckdb

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "app" / "dist"
con = duckdb.connect(os.environ.get("RETRASOS_DB", str(ROOT / "data" / "retrasos.duckdb")))

ROOT_CAUSES = {"meteorología", "capacidad ATC", "capacidad aeropuerto", "huelga", "equipamiento", "evento especial", "otra"}
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".json": "application/json"}


def rows(sql: str, params: list | None = None) -> list[dict]:
    cur = con.execute(sql, params or [])
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def airports(q: dict) -> list[dict]:
    country = q.get("country", ["Spain"])[0]
    min_arr = int(q.get("min_arrivals", ["20000"])[0])
    return rows("""SELECT * FROM airport_profile WHERE country = ? AND arrivals >= ?
                   ORDER BY delay_min DESC""", [country, min_arr])


def airport(icao: str) -> dict | None:
    prof = rows("SELECT * FROM airport_profile WHERE icao = ?", [icao])
    if not prof:
        return None
    months = rows("""SELECT strftime(day, '%Y-%m') AS month, sum(arrivals) AS arrivals, sum(delay_min) AS delay_min,
                            round(sum(delay_min) / nullif(sum(arrivals), 0), 2) AS min_per_arrival
                     FROM airport_day WHERE icao = ? GROUP BY 1 ORDER BY 1""", [icao])
    causes = rows("""SELECT code, name, family, sum(minutes) AS minutes
                     FROM airport_day_cause JOIN delay_cause USING (code)
                     WHERE icao = ? GROUP BY ALL ORDER BY minutes DESC""", [icao])
    worst = rows("""SELECT d.day, d.arrivals, d.delay_min, d.delayed_15_flights,
                           (SELECT string_agg(dc.name || ' (' || format('{:,}', x.minutes).replace(',', '.') || ')', ', ' ORDER BY x.minutes DESC)
                              FROM airport_day_cause x JOIN delay_cause dc USING (code)
                             WHERE x.icao = d.icao AND x.day = d.day) AS causes,
                           i.id AS incident_id, i.status AS incident_status, i.root_cause, i.note
                    FROM airport_day d LEFT JOIN incident i USING (icao, day)
                    WHERE d.icao = ? AND d.delay_min > 0
                    ORDER BY d.delay_min DESC LIMIT 15""", [icao])
    return {"profile": prof[0], "months": months, "causes": causes, "worst_days": worst}


def open_incident(body: dict) -> tuple[int, dict]:
    icao, day = str(body.get("icao", "")), str(body.get("day", ""))
    cause, note = str(body.get("root_cause", "")), str(body.get("note", ""))[:2000]
    if not re.fullmatch(r"[A-Z]{4}", icao) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        return 400, {"error": "icao o día no válidos"}
    if cause not in ROOT_CAUSES:
        return 400, {"error": f"causa raíz debe ser una de: {sorted(ROOT_CAUSES)}"}
    if not rows("SELECT 1 FROM airport_day WHERE icao = ? AND day = ?", [icao, day]):
        return 404, {"error": "ese aeropuerto-día no existe"}
    try:
        r = rows("""INSERT INTO incident (icao, day, root_cause, note) VALUES (?, ?, ?, ?)
                    RETURNING *""", [icao, day, cause, note])
    except duckdb.ConstraintException:
        return 409, {"error": "ya hay una incidencia para ese día"}
    return 201, r[0]


def close_incident(iid: int) -> tuple[int, dict]:
    r = rows("UPDATE incident SET status = 'cerrada' WHERE id = ? RETURNING *", [iid])
    return (200, r[0]) if r else (404, {"error": "no existe"})


def _json_default(o):
    if isinstance(o, (date, datetime)):
        return o.isoformat()
    return str(o)


class Handler(BaseHTTPRequestHandler):
    def send(self, code: int, payload, ctype="application/json"):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, default=_json_default).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/airports":
            return self.send(200, airports(parse_qs(u.query)))
        if m := re.fullmatch(r"/api/airports/([A-Z]{4})", u.path):
            d = airport(m[1])
            return self.send(200, d) if d else self.send(404, {"error": "no existe"})
        if u.path == "/api/incidents":
            return self.send(200, rows("""SELECT i.*, a.name FROM incident i JOIN airport a USING (icao)
                                          ORDER BY status, created_at DESC"""))
        return self.static(u.path)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except json.JSONDecodeError:
            return self.send(400, {"error": "JSON no válido"})
        if u.path == "/api/incidents":
            return self.send(*open_incident(body))
        if m := re.fullmatch(r"/api/incidents/(\d+)/close", u.path):
            return self.send(*close_incident(int(m[1])))
        self.send(404, {"error": "no existe"})

    def static(self, path: str):
        f = (DIST / path.lstrip("/")).resolve()
        if not f.is_relative_to(DIST) or not f.is_file():
            f = DIST / "index.html"
        if not f.is_file():
            return self.send(503, b"Falta construir la app: cd app && npm run build", "text/plain")
        self.send(200, f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"))

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"http://localhost:{port}")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
