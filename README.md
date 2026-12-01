# Weather-Aware Truck Routing

A React + Django app that helps a truck driver choose the **safest route** by combining forecast weather **at the time the truck will actually be there**, the **load weight**, and **travel time**.

**Live demo:** https://weather-aware-truck-routing-lovat.vercel.app · **Walkthrough (Loom):** https://www.loom.com/share/33a151c235f94cf39129db2e980bd862

![Three routes, a simulated storm on the direct corridor and the recommendation to take I-70](docs/screenshots/overview-storm.png)

---

## Requirements → implementation

| Requirement | How it is met |
| --- | --- |
| Origin, destination, departure, load weight | Type-ahead place search (Photon/OSM), local `datetime-local` departure, load slider with presets. Validated server-side (departure within 7 days, load 0–80,000 lb, distinct endpoints). |
| **3 route options** from a routing API | Valhalla **truck** costing (uses gross weight; truck-legal roads). Missing alternatives are filled with via-point detours and an OSRM fallback, and near-duplicates (>80% shared road) are rejected, so there are always 3 genuinely different routes. |
| Weather every **10 / 25 / 50 mi** at the **ETA** | Checkpoints are placed along each route at the chosen interval. Each ETA comes from per-segment truck travel time **plus FMCSA hours-of-service breaks/rest**, and the Open-Meteo hourly forecast is sampled at that exact time. |
| Risk from the rules | Direct encoding of the risk table + load rules in [`risk.py`](backend/trips/services/risk.py); every band edge is unit-tested. |
| Recommend best route | Lexicographic ranking exactly as specified (Severe miles → High miles → average risk → travel time), with No Travel miles ranked first. A plain-English explanation names the deciding criterion. |
| Routes, checkpoints, risk levels, ETAs, summaries on a map | MapLibre GL map: routes, risk-coloured segments, clickable checkpoints (weather + reasons), HOS stops, and route cards with risk ribbons. |
| **Weather heatmap** along the corridor with a **0–48 h slider** | GPU-rendered corridor heatmap (risk, wind, rain or snow), scrubbed or played smoothly; moving truck markers show where each truck is at that hour. |

---

## Running locally

Requirements: Python 3.12+, Node 20+. No API keys needed (all upstream services are free and keyless).

```bash
# Backend (http://127.0.0.1:8000)
cd backend
python -m venv .venv
.venv/Scripts/activate        # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements-dev.txt
python manage.py runserver

# Frontend (http://localhost:5173, proxies /api to Django)
cd frontend
npm install
npm run dev
```

Or run everything from Django: `npm run build` in `frontend/`, then open http://127.0.0.1:8000.

### Tests

```bash
cd backend && pytest          # 102 tests: risk bands, load rules, ranking, HOS, sampling, weather timing, routing, API contract
cd frontend && npm test       # band-score parity with the backend, truck positioning across rest stops, formatting
```

All backend tests use deterministic fake routing/weather providers and never touch the network.

---

## How it works

```mermaid
flowchart LR
  UI[React + MapLibre] -- POST /api/trips/plan --> P[TripPlanner]
  P --> R[RoutePlanner]
  R -->|truck costing| V[(Valhalla)]
  R -->|fallback| O[(OSRM)]
  P --> H[HOS timeline] --> S[Checkpoints every N mi + ETA]
  S --> W[OpenMeteoClient] --> OM[(Open-Meteo)]
  W --> K[Risk rules + load rules] --> Rec[Ranking + explanation]
  UI -- POST /api/trips/heatmap --> HM[Corridor grid × 50 hours] --> W
```

### 1. Three distinct truck routes
* **Valhalla `truck` costing** with gross weight = 35,000 lb tractor-trailer tare + load, so restricted roads are avoided and truck speeds are used.
* Public engines often return only 1–2 alternatives. The planner then routes through **via-points offset to either side of the corridor**, a standard way to force a different highway choice. Long detours are requested leg by leg and stitched together, because the public Valhalla server limits request length.
* Candidates sharing **>80%** of their length with an already-chosen route, or taking **>1.35×** the fastest time (relaxed to 1.8× only if needed), are discarded.
* If Valhalla is unavailable or the trip exceeds its distance limit, **OSRM** is used with per-segment times capped at 65 mph. The UI says so.
* Routes are labelled by the highways that set them apart (e.g. "via I-80 · I-88" vs "via I-70 · I-55").

### 2. ETA at every checkpoint
* The routing engine gives time per maneuver (Valhalla) or per segment (OSRM), which is spread over the polyline so **every vertex has a drive time**.
* **Hours of Service** (toggleable): 30-minute break after 8 h of driving, 10-hour rest after 11 h. On a 26-hour Chicago→Denver run, sampling weather without the rest would be ~10 hours off.
* Checkpoints sit at 0, N, 2N … miles plus the destination. Each represents the road halfway to its neighbours, so **"miles at each risk level" always sums exactly to the route length**.

### 3. Weather at the ETA
* Open-Meteo hourly forecast (HRRR/GFS blend) for wind, gusts, rain + showers, snowfall, temperature and visibility, all in US units.
* **Time semantics are respected:** wind is instantaneous, so it is interpolated between hours; precipitation is a preceding-hour total, so the hour bucket *containing* the ETA is used.
* Efficiency: points are snapped to a ~3.5 mi grid and de-duplicated across routes; every (cell, hour) is cached; uncached cells are fetched in concurrent multi-location batches grouped by similar ETA. Very long, finely sampled trips coarsen the grid automatically to stay within the free tier's rate limit, and the response says so.

### 4. Risk classification ([`risk.py`](backend/trips/services/risk.py))

| Condition | Low | Moderate | High | Severe | No Travel |
| --- | --- | --- | --- | --- | --- |
| Wind (mph) | <25 | 25–34 | 35–44 | 45–54 | ≥55 |
| Rain (in/hr) | <0.10 | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow (in/hr) | <0.5 | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

* Load rules: ≥55 mph → No Travel for any load; 45–54 mph and >30,000 lb → No Travel; 35–44 mph and >40,000 lb → Severe.
* A checkpoint's level is the **worst** of wind (after load rules), rain and snow, with human-readable reasons, e.g. *"Wind 37 mph → Severe (raised from High for 42,000 lb load)"*.
* **Boundaries:** forecasts are continuous, so each band's lower bound is inclusive (34.9 mph = Moderate, 35.0 = High; 0.25 in/hr = High). The No Travel bound follows the table literally: ≥55 mph, but >1.00 in/hr rain and >3.0 in/hr snow. "> 30,000 lb" is strict, so exactly 30,000 lb does not trigger.
* Wind risk uses **sustained** wind as the spec says. Gusts are shown alongside for the driver.

### 5. Recommendation ([`recommendation.py`](backend/trips/services/recommendation.py))
Routes are ranked lexicographically by:
1. No Travel miles (a hard stop is worse than any Severe mileage)
2. Severe miles
3. High miles
4. Distance-weighted average risk (Low = 0 … No Travel = 4)
5. Total trip time (driving + HOS rest)

Small tolerances (0.5 mi, 0.01 avg risk, 1 min) stop rounding noise from overriding a meaningful time difference. The response includes a verdict (`clear`, `tradeoff`, `caution`, `no_travel`) and, for every alternative, the criterion that decided it.

### 6. Heatmap and 0–48 h slider (performance)
* The backend builds a grid that is **regular in Web-Mercator space**, keeps only cells within 35 mi of any route, and returns 50 hourly frames. The grid spacing adapts so long trips stay within budget.
* The frontend paints **one pixel per cell** into a small canvas, upscales it with a soft blur, and drapes it on the map as a MapLibre **canvas source**. Pixels line up with the basemap exactly, and the GPU interpolates a smooth field.
* Scrubbing repaints only a few hundred pixels and re-uploads one small texture, with **no PNG encode/decode and no GeoJSON rebuild**. Fractional hours blend neighbouring frames, so playback is continuous rather than steppy.
* Measured in Chrome on an integrated AMD GPU: playback runs at the display's 144 fps whether the heatmap is on or off.
* Truck markers are positioned with a binary search over a pre-timed path (stops are encoded as zero-distance segments), so trucks visibly pause for HOS rest.

### Stress test (optional, clearly labelled)
Real weather is often calm, which hides the logic. The **"Stress test: simulate a storm"** toggle blends a synthetic storm cell into the live forecast, timed to meet the fastest truck. It only ever *raises* values, shows a "Simulated storm" badge, and can be switched off. It exists to demonstrate the load rules and the safety-vs-time trade-off on demand.

---

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Liveness |
| `GET` | `/api/meta` | Risk rules, intervals and limits (the UI legend renders from this, so there is a single source of truth) |
| `GET` | `/api/geocode?q=` | Place search |
| `POST` | `/api/trips/plan` | `{origin, destination, departure, load_lb, interval_mi, apply_hos, simulate_storm}` → routes, checkpoints, summaries, recommendation |
| `POST` | `/api/trips/heatmap` | `{routes, departure, load_lb, scenario?}` → corridor grid + 50 hourly frames |

Errors share one shape: `{"error": "...", "details": {...}}`. Validation errors return 400, upstream outages return 502 with a friendly message, and the planning endpoints are rate-limited.

---

## Deployment

A single Docker image: Node builds the SPA, and a slim Python image runs gunicorn. Django serves the API, and WhiteNoise serves the built assets with immutable caching for hashed files.

* **Vercel (live demo):** `vercel.json` builds the React app to Vercel's CDN and runs Django as one Python serverless function ([`api/index.py`](api/index.py)) for `/api/*`. Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false` and `DJANGO_SSL_REDIRECT=false` (Vercel already enforces HTTPS).
* **Render:** `render.yaml` is a ready blueprint (New → Blueprint → select the repo). It generates `DJANGO_SECRET_KEY` and health-checks `/api/health`.
* **Any Docker host:** `docker build -t truck-routing . && docker run -p 8000:8000 -e DJANGO_SECRET_KEY=... -e DJANGO_ALLOWED_HOSTS=your.host truck-routing`

| Variable | Default | Notes |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | — | Required when `DJANGO_DEBUG=false` (startup fails otherwise) |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,.onrender.com` | |
| `VALHALLA_URL`, `OSRM_URL`, `OPEN_METEO_URL`, `PHOTON_URL` | public endpoints | Point at self-hosted instances for production volume |
| `OPEN_METEO_API_KEY` | empty | Optional commercial key, which lifts the free-tier rate limit |

CI (GitHub Actions) runs the backend checks and tests, plus the frontend tests and production build, on every push.

---

## Assumptions and limitations

* **Free public services** (Valhalla, OSRM, Open-Meteo, Photon) have rate limits. Responses are cached, and failures are reported clearly rather than hanging. A production deployment would self-host routing and use a paid weather key.
* Public Valhalla rejects legs over ~1,500 km straight-line, so cross-country trips (e.g. NYC → LA) use OSRM with truck speed caps, and the UI notes this.
* HOS stops are placed at the exact drive-time limit; a real planner would snap them to truck stops.
* Forecasts are model output at ~3 km (HRRR) to ~13 km (GFS) resolution, and checkpoints use the nearest grid cell.
* The cache is in-process (gunicorn runs 1 worker × 8 threads). Scaling out would move it to Redis.

## Project structure

```
backend/
  config/                Django settings, URLs (API + SPA fallback)
  trips/api/             DRF views, serializers, error handler
  trips/services/
    providers/           Valhalla + OSRM clients behind one interface
    route_planner.py     3 distinct routes (alternates, via-point detours, fallback)
    hos.py               Hours-of-service timeline
    sampling.py          Checkpoints + ETAs
    weather.py           Open-Meteo client: batching, caching, time interpolation
    risk.py              Risk table + load rules (pure)
    recommendation.py    Ranking + explanation (pure)
    heatmap.py           Mercator corridor grid × 50 h
    scenario.py          Optional simulated storm
    trip_planner.py      Orchestration and response shaping
  trips/tests/           pytest suite with fake providers
frontend/src/
  api/                   Typed client + response types
  store/                 Zustand store (form, plan, heatmap, timeline)
  lib/                   Heatmap painter, risk colours, truck positioning, formatting
  components/            Form, route cards, checkpoint list, rules, time slider
  components/map/        MapLibre map, layers, popups
```
