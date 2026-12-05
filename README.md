# ¿Por qué se retrasan los vuelos en España?

Herramienta de análisis y operación sobre los retrasos de llegada en aeropuertos españoles en 2024 y 2025, construida con datos públicos de Eurocontrol.

**Demo en vivo: https://retrasos-aereos.vercel.app**

## La pregunta

Un responsable de operaciones quiere reducir los retrasos. Antes de invertir en nada necesita saber **qué tipo de problema tiene cada aeropuerto**, porque no se arregla igual un aeropuerto que se colapsa cuatro días al año por tormentas que uno que pierde minutos todos los días por falta de capacidad.

## Hallazgos

- **El 65 % de los minutos de retraso ATFM en España se atribuyen a la meteorología**. Le siguen la capacidad del aeropuerto (15 %) y la capacidad ATC (13 %).
- **Hay dos perfiles de aeropuerto muy distintos:**
  - **Agudo**: Palma, Barcelona, Lanzarote, Ibiza, Tenerife Norte. Más del 50 % del retraso es meteorológico y se concentra en pocos días. En Palma, **los 10 peores días suman el 40 % del retraso de dos años**. El peor fue el 11 de octubre de 2025, con 32.026 minutos y 297 de 428 llegadas con más de 15 minutos de retraso.
  - **Crónico**: Gran Canaria, Málaga, Alicante, Tenerife Sur. Más del 50 % del retraso se debe a capacidad (aeropuerto, ATC o personal). En Gran Canaria, el 68 % es capacidad del aeropuerto.
  - **Madrid es mixto**: tiene retraso pequeño pero casi diario (464 de 731 días), repartido entre meteorología y capacidad.
- **Palma es el aeropuerto con más retraso por llegada (2,02 min)**, más que Barcelona (1,48) o Madrid (0,57). El pico llega a finales de verano y en otoño: agosto de 2024 (5,53) y octubre de 2025 (5,27).

## Qué decisión permite tomar

| Perfil | Dónde invertir |
| --- | --- |
| Agudo | Anticipación: alerta meteorológica a 48 h, planes de contingencia y reprogramación preventiva en los días de riesgo |
| Crónico | Capacidad: ajustar la programación de slots a lo que el aeropuerto absorbe de verdad, y revisar recursos de ATC |
| Mixto | Separar primero los días de tormenta del retraso de fondo antes de decidir |

## La herramienta

Para cada aeropuerto, la app muestra su perfil y su evolución mes a mes, las causas del retraso y sus 15 peores días. Desde esa lista, el analista puede **abrir una incidencia** con la causa raíz real y una nota, y cerrarla cuando se resuelve. Es la parte de escritura: el sistema no solo enseña datos, también recoge lo que el equipo sabe sobre cada episodio.

## Cómo está hecho

```
Eurocontrol CSV ─► ingest.py + DuckDB ─► load_postgres.py ─► Neon Postgres ─► Vercel Function (TS) ─► app React/TS
                   limpieza, modelo y                        datos servidos    API de lectura         consola de
                   control de calidad                        e incidencias     y acciones             operaciones
```

**Por qué DuckDB y Postgres a la vez.** DuckDB hace el trabajo analítico (leer CSV, despivotar, agregar) en local y en segundos. Postgres sirve los datos y guarda las incidencias, porque las acciones de escritura necesitan una base de datos transaccional y siempre disponible. Es la separación clásica entre procesado (OLAP) y servicio (OLTP).

**Modelo de datos** (`src/model.sql`, `src/ingest.py` y `src/load_postgres.py`):

- `airport`: aeropuerto (ICAO, nombre, país)
- `delay_cause`: código de causa ATFM con su familia (meteorología, ATC, aeropuerto, otros)
- `airport_day`: llegadas y minutos de retraso de un aeropuerto en un día
- `airport_day_cause`: minutos de un aeropuerto-día atribuidos a cada causa (el CSV ancho, pasado a filas)
- `airport_profile`: vista derivada con la clasificación agudo, crónico o mixto
- `incident`: lo que escriben los analistas, solo en Postgres. Sobrevive a cada nueva carga. En la demo pública se borra a las 24 h y tiene un tope de 200.

**Reglas de clasificación**:
- **Agudo**: al menos el 50 % del retraso es meteorológico y al menos el 25 % se concentra en los 10 peores días.
- **Crónico**: al menos el 50 % del retraso es de capacidad (códigos C, G y S).
- **Mixto**: el resto.

**Decisiones y problemas encontrados**

- **Fuente de datos.** El plan inicial era OpenSky, pero no tiene horarios programados, así que no permite calcular retrasos. Además, su histórico de vuelos exige cuenta. Eurocontrol publica el retraso ya atribuido a una causa, que es justo lo que responde al *porqué*.
- **Codificación.** El CSV mezcla líneas en UTF-8 y en Latin-1, y salía «MÃ¡laga». Se decodifica línea a línea.
- **Control de calidad.** Al cargar se comprueba que la suma por causas cuadra con el total de cada día. Hoy cuadra en los 201.702 aeropuerto-día.
- **Stack.** La primera versión servía la API desde DuckDB con Python. Para desplegarla sin servidor se separó el servicio en Postgres (Neon) y una única Vercel Function en TypeScript, con un router interno.

## Límites

- Solo incluye **retraso ATFM**, el que impone la gestión del flujo de tráfico aéreo. No incluye el retraso causado por aerolíneas (tripulación, embarque, avión anterior), que en Europa suele ser la mayor parte del retraso total.
- La causa la declara el proveedor de navegación aérea. La tabla de incidencias existe precisamente para registrar la causa raíz real cuando difiere.

## Siguientes pasos

1. Cruzar con avisos meteorológicos de AEMET para medir cuántos días agudos se podían haber anticipado a 48 h.
2. Añadir rotaciones de aviones con OpenSky (requiere cuenta gratuita) para estimar el retraso que se propaga a otros aeropuertos.
3. Añadir permisos por rol: el analista abre incidencias y el responsable las cierra.

## Ejecutar

```bash
# 1. Datos: descarga, limpia y modela en DuckDB; después publica en Postgres
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python src/ingest.py
echo 'DATABASE_URL=postgresql://...' > .env     # cualquier Postgres; la demo usa Neon
.venv/bin/python src/load_postgres.py

# 2. API y app
npm install && npm --prefix app install
npx vercel dev                                  # http://localhost:3000

# Tests
.venv/bin/python -m unittest discover tests     # modelo en DuckDB
npm test && npm run typecheck                   # validación de la API
```

En Vercel basta con definir `DATABASE_URL`. `vercel.json` construye la app y reescribe `/api/*` a la función.

Fuente: [Eurocontrol, Airport arrival ATFM delays](https://ansperformance.eu/).
