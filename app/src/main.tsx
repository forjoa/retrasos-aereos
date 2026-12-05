import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type Profile = {
  icao: string; name: string; arrivals: number; delay_min: number; days_with_delay: number; days: number;
  min_per_arrival: number; pct_top10_days: number | null; pct_weather: number | null; pct_capacity: number | null;
  problem_type: "agudo" | "crónico" | "mixto" | "sin retrasos";
};
type Month = { month: string; arrivals: number; delay_min: number; min_per_arrival: number };
type Cause = { code: string; name: string; family: string; minutes: number };
type Day = {
  day: string; arrivals: number; delay_min: number; delayed_15_flights: number; causes: string;
  incident_id: number | null; incident_status: string | null; root_cause: string | null; note: string | null;
};
type Detail = { profile: Profile; months: Month[]; causes: Cause[]; worst_days: Day[] };
type Incident = { id: number; icao: string; name: string; day: string; root_cause: string; note: string; status: string };

const ROOT_CAUSES = ["meteorología", "capacidad ATC", "capacidad aeropuerto", "huelga", "equipamiento", "evento especial", "otra"];
const ADVICE: Record<Profile["problem_type"], string> = {
  agudo: "El retraso llega de golpe en pocos días de tormenta. Lo que más rinde es anticiparse: alerta meteorológica a 48 h, plan de contingencia y reprogramación preventiva.",
  crónico: "El retraso es estructural y diario. Lo que más rinde es la capacidad: ajustar la programación de slots a lo que el aeropuerto absorbe de verdad.",
  mixto: "Mezcla de meteorología y capacidad. Separa los días de tormenta del retraso de fondo antes de decidir.",
  "sin retrasos": "Sin retrasos ATFM registrados en el periodo.",
};
const nf = new Intl.NumberFormat("es-ES");
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const fmtDay = (d: string) => new Date(d + "T12:00:00").toLocaleDateString("es-ES", { day: "numeric", month: "short", year: "numeric" });

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, init);
  const body = await r.json();
  if (!r.ok) throw new Error(body.error ?? r.statusText);
  return body as T;
}

function Bar({ value, max, tone }: { value: number; max: number; tone?: string }) {
  return <div className="bar"><i className={tone} style={{ width: `${max ? (100 * value) / max : 0}%` }} /></div>;
}

function IncidentForm({ icao, day, onDone }: { icao: string; day: string; onDone: () => void }) {
  const [cause, setCause] = useState(ROOT_CAUSES[0]);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api("/api/incidents", { method: "POST", body: JSON.stringify({ icao, day, root_cause: cause, note }) });
      onDone();
    } catch (x) { setErr((x as Error).message); }
  };
  return (
    <form className="inc-form" onSubmit={submit}>
      <label>Causa raíz <select value={cause} onChange={(e) => setCause(e.target.value)}>
        {ROOT_CAUSES.map((c) => <option key={c}>{c}</option>)}</select></label>
      <label>Nota <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Qué pasó y qué se hizo" /></label>
      <button className="primary">Guardar</button>
      {err && <span className="err">{err}</span>}
    </form>
  );
}

function AirportDetail({ icao, reload }: { icao: string; reload: () => void }) {
  const [d, setD] = useState<Detail | null>(null);
  const [openDay, setOpenDay] = useState<string | null>(null);
  const load = () => api<Detail>(`/api/airports/${icao}`).then(setD);
  useEffect(() => { setD(null); setOpenDay(null); load(); }, [icao]);
  if (!d) return <section className="detail"><p className="muted">Cargando…</p></section>;
  const p = d.profile;
  const maxM = Math.max(...d.months.map((m) => m.min_per_arrival));
  const maxC = Math.max(...d.causes.map((c) => c.minutes));
  const close = async (id: number) => { await api(`/api/incidents/${id}/close`, { method: "POST" }); load(); reload(); };
  return (
    <section className="detail">
      <header>
        <h2>{p.name} <span className="muted">{p.icao}</span></h2>
        <span className={`pill ${p.problem_type}`}>Problema {p.problem_type}</span>
      </header>
      <p className="advice">{ADVICE[p.problem_type]}</p>
      <div className="kpis">
        <div><b>{p.min_per_arrival.toLocaleString("es-ES")}</b><span>min de retraso por llegada</span></div>
        <div><b>{(p.pct_top10_days ?? 0).toLocaleString("es-ES")} %</b><span>del retraso en sus 10 peores días</span></div>
        <div><b>{nf.format(p.days_with_delay)}</b><span>de {p.days} días con retraso</span></div>
        <div><b>{nf.format(p.delay_min)}</b><span>min de retraso en total</span></div>
      </div>
      <div className="two">
        <div>
          <h3>Minutos por llegada, mes a mes</h3>
          <div className="months">
            {d.months.map((m) => (
              <div key={m.month} className="mrow" title={`${nf.format(m.delay_min)} min, ${nf.format(m.arrivals)} llegadas`}>
                <span>{MONTHS[+m.month.slice(5) - 1]} {m.month.slice(2, 4)}</span>
                <Bar value={m.min_per_arrival} max={maxM} /><em>{m.min_per_arrival.toLocaleString("es-ES")}</em>
              </div>))}
          </div>
        </div>
        <div>
          <h3>Causas</h3>
          {d.causes.map((c) => (
            <div key={c.code} className="crow"><span>{c.name}</span>
              <Bar value={c.minutes} max={maxC} tone={c.family === "meteorología" ? "w" : c.family === "ATC" ? "a" : ""} />
              <em>{nf.format(c.minutes)}</em></div>))}
        </div>
      </div>
      <h3>Peores días: revisa y documenta</h3>
      <div className="scroll"><table>
        <thead><tr><th>Día</th><th className="num">Retraso (min)</th><th className="num">Vuelos +15 min</th><th>Causas declaradas</th><th>Incidencia</th></tr></thead>
        <tbody>{d.worst_days.map((w) => (
          <tr key={w.day}>
            <td className="nowrap">{fmtDay(w.day)}</td><td className="num">{nf.format(w.delay_min)}</td>
            <td className="num">{nf.format(w.delayed_15_flights)} / {nf.format(w.arrivals)}</td><td>{w.causes}</td>
            <td>{w.incident_id ? (
              <div className="inc"><span className={`pill ${w.incident_status}`}>{w.incident_status}</span> {w.root_cause}
                {w.note && <small>{w.note}</small>}
                {w.incident_status === "abierta" && <button onClick={() => close(w.incident_id!)}>Cerrar</button>}</div>
            ) : openDay === w.day ? (
              <IncidentForm icao={icao} day={w.day} onDone={() => { setOpenDay(null); load(); reload(); }} />
            ) : <button onClick={() => setOpenDay(w.day)}>Abrir incidencia</button>}</td>
          </tr>))}</tbody>
      </table></div>
    </section>
  );
}

function App() {
  const [list, setList] = useState<Profile[]>([]);
  const [sel, setSel] = useState(() => location.hash.slice(1) || "LEPA");
  const [incs, setIncs] = useState<Incident[]>([]);
  const [err, setErr] = useState("");
  const loadIncs = () => api<Incident[]>("/api/incidents").then(setIncs).catch(() => {});
  useEffect(() => {
    api<Profile[]>("/api/airports").then(setList).catch((e) => setErr(e.message));
    loadIncs();
    const h = () => setSel(location.hash.slice(1) || "LEPA");
    addEventListener("hashchange", h);
    return () => removeEventListener("hashchange", h);
  }, []);
  const maxMpa = Math.max(1, ...list.map((a) => a.min_per_arrival));
  const open = incs.filter((i) => i.status === "abierta");
  return (
    <>
      <header className="top">
        <h1>¿Por qué se retrasan los vuelos en España?</h1>
        <p>Retrasos ATFM de llegada, 2024–2025, Eurocontrol. Hay dos problemas distintos: aeropuertos con <b>retraso agudo</b>, concentrado en días de tormenta, y aeropuertos con <b>retraso crónico</b> por falta de capacidad. Cada uno pide una respuesta distinta.</p>
      </header>
      {err && <p className="err pad">No se pudo cargar la API: {err}</p>}
      <main>
        <nav className="list">
          <h3>Aeropuertos con más de 20.000 llegadas</h3>
          {list.map((a) => (
            <a key={a.icao} href={`#${a.icao}`} className={a.icao === sel ? "on" : ""}>
              <span className="nm">{a.name}</span><span className={`dot ${a.problem_type}`} title={a.problem_type} />
              <Bar value={a.min_per_arrival} max={maxMpa} /><em>{a.min_per_arrival.toLocaleString("es-ES")}</em>
            </a>))}
          <p className="muted small">Barra: minutos de retraso por llegada. Punto: <span className="dot agudo" /> agudo <span className="dot crónico" /> crónico <span className="dot mixto" /> mixto</p>
          <h3>Incidencias abiertas ({open.length})</h3>
          {open.length === 0 && <p className="muted small">Ninguna. Ábrelas desde la tabla de peores días.</p>}
          {open.map((i) => <a key={i.id} href={`#${i.icao}`} className="incl">{i.name} · {fmtDay(i.day)}<small>{i.root_cause}</small></a>)}
        </nav>
        {sel && <AirportDetail icao={sel} reload={loadIncs} />}
      </main>
      <footer className="pad muted small">Fuente: Eurocontrol, Airport arrival ATFM delays. Solo incluye retraso impuesto por la gestión del flujo de tráfico, no el atribuible a aerolíneas.</footer>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
