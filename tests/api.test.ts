// Tests de la validación de incidencias (sin base de datos). Ejecutar: npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { validateIncident } from "../api/index.ts";

const ok = { icao: "LEPA", day: "2025-10-11", root_cause: "meteorología", note: "x" };

test("acepta una incidencia válida", () => assert.deepEqual(validateIncident(ok), ok));
test("rechaza ICAO en minúsculas", () => assert.equal(typeof validateIncident({ ...ok, icao: "lepa" }), "string"));
test("rechaza fecha mal formada", () => assert.equal(typeof validateIncident({ ...ok, day: "11/10/2025" }), "string"));
test("rechaza causa raíz desconocida", () => assert.equal(typeof validateIncident({ ...ok, root_cause: "magia" }), "string"));
test("recorta notas largas", () => {
  const v = validateIncident({ ...ok, note: "a".repeat(5000) });
  assert.ok(typeof v !== "string" && v.note.length === 2000);
});
test("acepta cuerpo vacío sin romper", () => assert.equal(typeof validateIncident(undefined), "string"));
