# Fuel Route API

Django 6.1 API that takes a start and finish inside the USA and returns the driving route, the cheapest places to fuel up along it (500-mile range), and the total fuel spend (10 mpg).

```bash
uv venv && uv pip install -r requirements-dev.txt     # or: python -m venv .venv && pip install -r requirements-dev.txt
python manage.py migrate && python manage.py load_stations
python manage.py runserver
```

| Endpoint | What |
|---|---|
| `GET /api/route/?start=New York, NY&finish=Los Angeles, CA` | JSON plan (POST with `{"start": ..., "finish": ...}` also works) |
| `GET /api/route/map/?start=...&finish=...` | Same plan drawn on a Leaflet map |
| `GET /` | Tiny form for the map view |

`start` / `finish` accept `City, ST`, a street address, or `lat,lon`. Optional: `start_tank_percent` (0-100, default 100).

Response (abridged):

```json
{
  "route": {"distance_miles": 2793.9, "duration_hours": 49.78, "geometry": {"type": "LineString", "coordinates": [...]}},
  "fuel": {
    "total_cost": 700.63, "gallons_needed": 279.39, "gallons_purchased": 229.39,
    "stops": [{"stop": 1, "name": "SHEETZ #791", "city": "North Jackson", "state": "OH", "lat": 41.09, "lon": -80.65,
               "mile_marker": 400.0, "price_per_gallon": 3.066, "gallons_purchased": 35.28, "cost": 108.16, "detour_miles": 2.8}]
  },
  "meta": {"external_api_calls": 1, "elapsed_ms": 62.1},
  "map_url": "http://localhost:8000/api/route/map/?start=..."
}
```

Errors are `{"error": "..."}` with 400 (bad input / outside the contiguous USA), 404 (unknown place, no drivable route), 422 (a stretch longer than one tank has no fuel at all), 502 (routing service down).

## How it works

1. **Geocode, offline first.** `lat,lon` is parsed; `City, ST` is resolved from a bundled GeoNames gazetteer (zero network calls); only free-form addresses go to Nominatim (cached).
2. **One routing call.** OSRM (free, keyless) returns the full road geometry in a single request. Results are cached by endpoints, so a repeat request makes **zero** upstream calls. The base URL is configurable (`OSRM_BASE_URL`) for a self-hosted server.
3. **Stations near the route, in microseconds.** The route is resampled every 0.5 mile and put in a `scipy` KD-tree; all ~3.8k stations are queried at once for "nearest route point", giving each its distance off-route and its mile marker. Corridor: 10 miles, widened to 25 then 50 only if a gap would otherwise exceed the range.
4. **Optimal plan, in two stages** (`routing/services/planner.py`):
   * *Which stops.* An exact DP over (station, fuel on arrival) minimises fuel cost plus a small per-stop penalty. The penalty is what makes the answer sane: without it the textbook optimum hops between stations a cent apart, which no driver would do.
   * *How much.* The classic greedy (buy just enough to reach a strictly cheaper stop, otherwise fill up) on the chosen stops, giving exact fractional gallons.
   
   Both are tested against an exhaustive-search oracle on hundreds of random instances.
5. **Cost** = sum of gallons x price at each stop.

Typical timings on a laptop: cross-country plan **~60 ms** compute, ~1 s on the first request (the public OSRM server), ~75 ms on a repeat.

## Assumptions (all flagged in code, all configurable in `config/settings.py`)

* The vehicle **starts with a full tank and that first tank is not billed**; only fuel bought at stops is charged, and it arrives with ~0 left. Pass `start_tank_percent=0` to cost the whole trip.
* The CSV has **no coordinates**. Each station is placed at its **city centre** (GeoNames), so the detour figure is approximate. 17 stations whose city is not in GeoNames are skipped; the Canadian rows are dropped.
* The CSV lists several prices for some stations; the **lowest** is used.
* Per stop, the planner charges a penalty of `(2 x detour + 10 miles) x price / mpg` to decide *which* stops are worth making. It is not added to the reported cost.
* An "empty" tank still has a 10-mile reserve to reach the first pump.
* Only the contiguous USA is routable (that is where the dataset is).

## Layout

```
routing/services/   geo.py (numpy geodesy, polyline, simplify) · places.py (gazetteer) · geocoding.py
                    osrm.py · stations.py (in-memory index) · planner.py (DP + greedy) · trip.py (orchestration)
routing/views.py    thin JSON + map views, errors mapped from RoutingError.status
routing/management/ load_stations, build_places
tests/              32 tests: planner vs brute force, API with a fake OSRM, geocoding, geometry
```

`python -m pytest` runs everything offline.
