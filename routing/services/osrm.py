"""Single-call driving route from the free OSRM demo server."""

from dataclasses import dataclass

import numpy as np
from django.conf import settings
from django.core.cache import cache

from . import http
from .errors import NoRouteFound, UpstreamError
from .geo import decode_polyline, simplify

METERS_PER_MILE = 1609.344


@dataclass(frozen=True)
class Route:
    points: np.ndarray  # (n, 2) lat/lon along the road network
    distance_miles: float
    duration_hours: float
    display_line: np.ndarray  # Douglas-Peucker simplified, for the map response


def fetch_route(start: tuple[float, float], finish: tuple[float, float]) -> Route:
    """One OSRM request for the full geometry; cached by rounded endpoints
    (~10 m), so repeat requests cost no upstream calls at all."""
    key = "route:{:.4f},{:.4f};{:.4f},{:.4f}".format(*start, *finish)
    if (hit := cache.get(key)) is not None:
        return hit

    coords = f"{start[1]:.6f},{start[0]:.6f};{finish[1]:.6f},{finish[0]:.6f}"
    data = http.get_json(
        f"{settings.OSRM_BASE_URL}/route/v1/driving/{coords}",
        {"overview": "full", "geometries": "polyline6", "steps": "false", "alternatives": "false"},
        service="OSRM routing",
    )
    code = data.get("code")
    if code in {"NoRoute", "NoSegment"}:
        raise NoRouteFound("No drivable route between those two locations.", osrm_code=code)
    if code != "Ok" or not data.get("routes"):
        raise UpstreamError(f"OSRM routing failed: {data.get('message', code)}")

    best = data["routes"][0]
    points = decode_polyline(best["geometry"], precision=6)
    route = Route(
        points=points,
        display_line=simplify(points),
        distance_miles=best["distance"] / METERS_PER_MILE,
        duration_hours=best["duration"] / 3600,
    )
    cache.set(key, route, settings.ROUTE_CACHE_SECONDS)
    return route
