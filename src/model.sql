-- Vistas derivadas y acciones del modelo. Se ejecuta al final de ingest.py.

-- Perfil de cada aeropuerto: cuánto retraso tiene y de qué tipo es su problema.
CREATE OR REPLACE VIEW airport_profile AS
WITH totals AS (
  SELECT icao, sum(arrivals) AS arrivals, sum(delay_min) AS delay_min,
         count(*) FILTER (WHERE delay_min > 0) AS days_with_delay, count(*) AS days
  FROM airport_day GROUP BY icao
), ranked AS (
  SELECT icao, delay_min, row_number() OVER (PARTITION BY icao ORDER BY delay_min DESC) AS rk
  FROM airport_day
), top10 AS (
  SELECT icao, sum(delay_min) AS top10_min FROM ranked WHERE rk <= 10 GROUP BY icao
), fam AS (
  SELECT icao,
         sum(minutes) FILTER (WHERE family = 'meteorología') AS weather_min,
         sum(minutes) FILTER (WHERE code IN ('C', 'G', 'S')) AS capacity_min
  FROM airport_day_cause JOIN delay_cause USING (code) GROUP BY icao
)
SELECT a.icao, a.name, a.country, t.arrivals, t.delay_min, t.days_with_delay, t.days,
       round(t.delay_min / nullif(t.arrivals, 0), 2) AS min_per_arrival,
       round(100.0 * top10_min / nullif(t.delay_min, 0), 1) AS pct_top10_days,
       round(100.0 * coalesce(weather_min, 0) / nullif(t.delay_min, 0), 1) AS pct_weather,
       round(100.0 * coalesce(capacity_min, 0) / nullif(t.delay_min, 0), 1) AS pct_capacity,
       CASE
         WHEN t.delay_min = 0 THEN 'sin retrasos'
         WHEN coalesce(weather_min, 0) >= 0.5 * t.delay_min AND top10_min >= 0.25 * t.delay_min THEN 'agudo'
         WHEN coalesce(capacity_min, 0) >= 0.5 * t.delay_min THEN 'crónico'
         ELSE 'mixto'
       END AS problem_type
FROM airport a JOIN totals t USING (icao) LEFT JOIN top10 USING (icao) LEFT JOIN fam USING (icao);

-- Acción del modelo: un analista abre una incidencia sobre un aeropuerto-día.
-- No se borra al volver a ingerir: es lo que escribe el usuario.
CREATE SEQUENCE IF NOT EXISTS incident_seq;
CREATE TABLE IF NOT EXISTS incident (
  id INTEGER PRIMARY KEY DEFAULT nextval('incident_seq'),
  icao VARCHAR NOT NULL,
  day DATE NOT NULL,
  root_cause VARCHAR NOT NULL,
  note VARCHAR,
  status VARCHAR NOT NULL DEFAULT 'abierta',
  created_at TIMESTAMP NOT NULL DEFAULT current_timestamp,
  UNIQUE (icao, day)
);
