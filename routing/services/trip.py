"""Orchestrates one request: geocode -> route (1 call) -> corridor -> plan."""

import time

import numpy as np
from django.conf import settings
from scipy.spatial import cKDTree

from . import geocoding, http, planner, stations
from .errors import InvalidInput, NoFeasiblePlan
from .geo import chord_to_miles, cumulative_miles, miles_to_chord, resample, to_unit_xyz
from .osrm import fetch_route

SAMPLE_SPACING_MILES = 0.5  # along-route position error is at most half of this


def plan_trip(start_query: str, finish_query: str, start_tank_percent: float | None = None) -> dict:
    t0 = time.perf_counter()
    http.calls.set(0)

    capacity_gal = settings.VEHICLE_RANGE_MILES / settings.VEHICLE_MPG
    pct = settings.DEFAULT_START_TANK_PERCENT if start_tank_percent is None else start_tank_percent
    if not 0 <= pct <= 100:
        raise InvalidInput("'start_tank_percent' must be between 0 and 100.", field="start_tank_percent")

    start = geocoding.resolve(start_query, "start")
    finish = geocoding.resolve(finish_query, "finish")
    route = fetch_route((start.lat, start.lon), (finish.lat, finish.lon))

    # Position of every station along the route, in miles from the start.
    raw_cum = cumulative_miles(route.points)
    scale = route.distance_miles / raw_cum[-1] if raw_cum[-1] else 1.0  # match OSRM's road distance
    samples, marks = resample(route.points, raw_cum, SAMPLE_SPACING_MILES)
    along = marks * scale

    index = stations.load()
    corridor_steps = settings.FUEL_CORRIDOR_STEPS_MILES
    nearest, idx = cKDTree(to_unit_xyz(samples[:, 0], samples[:, 1])).query(
        index.xyz, distance_upper_bound=miles_to_chord(corridor_steps[-1])
    )
    on_route = np.isfinite(nearest)
    off_miles = np.where(on_route, chord_to_miles(nearest), np.inf)
    station_pos = np.where(on_route, along[np.minimum(idx, len(along) - 1)], np.inf)

    capacity_miles = settings.VEHICLE_RANGE_MILES
    start_range = max(capacity_miles * pct / 100, settings.EMPTY_TANK_RESERVE_MILES)
    purchases, corridor_used, candidates, last_error = None, None, None, None
    for radius in corridor_steps:
        candidates = np.flatnonzero(off_miles <= radius)
        candidates = candidates[np.argsort(station_pos[candidates], kind="stable")]
        try:
            price_per_mile = index.price[candidates] / settings.VEHICLE_MPG
            stop_cost = (2 * off_miles[candidates] + settings.STOP_OVERHEAD_MILES) * price_per_mile
            purchases = planner.plan(
                station_pos[candidates], price_per_mile, stop_cost, route.distance_miles, capacity_miles, start_range
            )
            corridor_used = radius
            break
        except NoFeasiblePlan as exc:
            last_error = exc
    if purchases is None:
        last_error.extra["corridor_miles_tried"] = list(corridor_steps)
        raise last_error

    mpg = settings.VEHICLE_MPG
    stops, total_cost, total_gallons = [], 0.0, 0.0
    for p in purchases:
        k = candidates[p.index]
        row, gallons = index.stations[k], p.miles_bought / mpg
        cost = gallons * index.price[k]
        total_cost += cost
        total_gallons += gallons
        stops.append(
            {
                "stop": len(stops) + 1,
                "name": row.name,
                "address": row.address,
                "city": row.city,
                "state": row.state,
                "lat": row.latitude,
                "lon": row.longitude,
                "mile_marker": round(float(station_pos[k]), 1),
                "detour_miles": round(float(off_miles[k]) * 2, 1),  # there and back to the route
                "price_per_gallon": round(float(index.price[k]), 3),
                "gallons_arriving_with": round(p.miles_on_arrival / mpg, 2),
                "gallons_purchased": round(gallons, 2),
                "cost": round(cost, 2),
            }
        )

    return {
        "start": {"query": start.query, "label": start.label, "lat": start.lat, "lon": start.lon},
        "finish": {"query": finish.query, "label": finish.label, "lat": finish.lat, "lon": finish.lon},
        "route": {
            "distance_miles": round(route.distance_miles, 1),
            "duration_hours": round(route.duration_hours, 2),
            "geometry": {  # GeoJSON, ready for Leaflet / Mapbox / geojson.io
                "type": "LineString",
                "coordinates": np.round(route.display_line[:, ::-1], 5).tolist(),
            },
        },
        "fuel": {
            "vehicle": {"range_miles": capacity_miles, "mpg": mpg, "tank_gallons": capacity_gal},
            "start_tank_percent": pct,
            "gallons_needed": round(route.distance_miles / mpg, 2),
            "gallons_purchased": round(total_gallons, 2),
            "total_cost": round(total_cost, 2),
            "stops": stops,
        },
        "meta": {
            "external_api_calls": http.calls.get(),
            "corridor_miles": corridor_used,
            "candidate_stations": int(len(candidates)),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        },
    }
