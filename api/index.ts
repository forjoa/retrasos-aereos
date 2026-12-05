// API de la app: una sola Vercel Function. vercel.json reescribe /api/<ruta> a /api?path=<ruta>.
//
// GET  /api/airports?country=Spain&min_arrivals=20000   perfiles de aeropuerto
// GET  /api/airports/<ICAO>                             detalle: meses, causas, peores días
// GET  /api/incidents                                   incidencias de los analistas
// POST /api/incidents   {icao, day, root_cause, note}   acción: abrir incidencia
// POST /api/incidents/<id>/close                        acción: cerrar incidencia
//
// Es una demo pública: las incidencias se borran a las 24 h y hay un tope de MAX_INCIDENTS.
import { neon } from "@neondatabase/serverless";

export const ROOT_CAUSES = ["meteorología", "capacidad ATC", "capacidad aeropuerto", "huelga", "equipamiento", "evento especial", "otra"];
const MAX_INCIDENTS = 200;

type Sql = ReturnType<typeof neon>;
let db: Sql | undefined;
const sql = (): Sql => (db ??= neon(process.env.DATABASE_URL!));
const q = (text: string, params: unknown[] = []) => sql().query(text, params) as Promise<Record<string, unknown>[]>;

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });

export type NewIncident = { icao: string; day: string; root_cause: string; note: string };

// Validación pura, sin base de datos: la cubren los tests.
export function validateIncident(body: unknown): NewIncident | string {
  const b = (body ?? {}) as Record<string, unknown>;
  const icao = String(b.icao ?? ""), day = String(b.day ?? "");
  const root_cause = String(b.root_cause ?? ""), note = String(b.note ?? "").slice(0, 2000);
  if (!/^[A-Z]{4}$/.test(icao) || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return "icao o día no válidos";
  if (!ROOT_CAUSES.includes(root_cause)) return `causa raíz debe ser una de: ${ROOT_CAUSES.join(", ")}`;
  return { icao, day, root_cause, note };
}

async function airports(url: URL) {
  const country = url.searchParams.get("country") ?? "Spain";
  const minArr = Number(url.searchParams.get("min_arrivals") ?? 20000) || 0;
  return q("SELECT * FROM airport_profile WHERE country = $1 AND arrivals >= $2 ORDER BY delay_min DESC", [country, minArr]);
}

async function airport(icao: string) {
  const [profile] = await q("SELECT * FROM airport_profile WHERE icao = $1", [icao]);
  if (!profile) return null;
  const [months, causes, worst] = await Promise.all([
    q(`SELECT to_char(day, 'YYYY-MM') AS month, sum(arrivals)::int AS arrivals, sum(delay_min)::int AS delay_min,
              round(sum(delay_min)::numeric / nullif(sum(arrivals), 0), 2)::float AS min_per_arrival
       FROM airport_day WHERE icao = $1 GROUP BY 1 ORDER BY 1`, [icao]),
    q(`SELECT code, name, family, sum(minutes)::int AS minutes FROM airport_day_cause JOIN delay_cause USING (code)
       WHERE icao = $1 GROUP BY code, name, family ORDER BY minutes DESC`, [icao]),
    q(`SELECT to_char(d.day, 'YYYY-MM-DD') AS day, d.arrivals, d.delay_min, d.delayed_15_flights,
              (SELECT string_agg(dc.name || ' (' || replace(to_char(x.minutes, 'FM999,999,999'), ',', '.') || ')', ', ' ORDER BY x.minutes DESC)
                 FROM airport_day_cause x JOIN delay_cause dc USING (code) WHERE x.icao = d.icao AND x.day = d.day) AS causes,
              i.id AS incident_id, i.status AS incident_status, i.root_cause, i.note
       FROM airport_day d LEFT JOIN incident i USING (icao, day)
       WHERE d.icao = $1 AND d.delay_min > 0 ORDER BY d.delay_min DESC LIMIT 15`, [icao]),
  ]);
  return { profile, months, causes, worst_days: worst };
}

async function openIncident(body: unknown) {
  const v = validateIncident(body);
  if (typeof v === "string") return json(400, { error: v });
  await q("DELETE FROM incident WHERE created_at < now() - interval '24 hours'");
  const [{ n }] = await q("SELECT count(*)::int AS n FROM incident");
  if ((n as number) >= MAX_INCIDENTS) return json(429, { error: "demo llena, vuelve mañana" });
  const [exists] = await q("SELECT 1 FROM airport_day WHERE icao = $1 AND day = $2", [v.icao, v.day]);
  if (!exists) return json(404, { error: "ese aeropuerto-día no existe" });
  const [row] = await q(
    `INSERT INTO incident (icao, day, root_cause, note) VALUES ($1, $2, $3, $4)
     ON CONFLICT (icao, day) DO NOTHING RETURNING *`, [v.icao, v.day, v.root_cause, v.note]);
  return row ? json(201, row) : json(409, { error: "ya hay una incidencia para ese día" });
}

async function route(req: Request): Promise<Response> {
  const url = new URL(req.url);
  const path = "/" + (url.searchParams.get("path") ?? "").replace(/^\/+|\/+$/g, "");
  let m: RegExpMatchArray | null;
  if (req.method === "GET") {
    if (path === "/airports") return json(200, await airports(url));
    if ((m = path.match(/^\/airports\/([A-Z]{4})$/))) {
      const d = await airport(m[1]);
      return d ? json(200, d) : json(404, { error: "no existe" });
    }
    if (path === "/incidents") {
      await q("DELETE FROM incident WHERE created_at < now() - interval '24 hours'");
      return json(200, await q(`SELECT i.id, i.icao, a.name, to_char(i.day, 'YYYY-MM-DD') AS day, i.root_cause, i.note, i.status
                                FROM incident i JOIN airport a USING (icao) ORDER BY i.status, i.created_at DESC`));
    }
  }
  if (req.method === "POST") {
    let body: unknown;
    const text = await req.text();
    try { body = text ? JSON.parse(text) : {}; } catch { return json(400, { error: "JSON no válido" }); }
    if (path === "/incidents") return openIncident(body);
    if ((m = path.match(/^\/incidents\/(\d+)\/close$/))) {
      const [row] = await q("UPDATE incident SET status = 'cerrada' WHERE id = $1 RETURNING *", [Number(m[1])]);
      return row ? json(200, row) : json(404, { error: "no existe" });
    }
  }
  return json(404, { error: "no existe" });
}

export default {
  async fetch(req: Request): Promise<Response> {
    try {
      return await route(req);
    } catch (e) {
      console.error(e);
      return json(500, { error: "error interno" });
    }
  },
};
