"""In-memory spatial index over the fuel stations."""

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from routing.models import FuelStation

from .geo import to_unit_xyz


@dataclass(frozen=True)
class StationIndex:
    stations: tuple  # FuelStation-ish rows, aligned with the arrays below
    xyz: np.ndarray
    price: np.ndarray  # $/gal


@lru_cache(maxsize=1)
def load() -> StationIndex:
    """Loaded once per process (6.6k rows, a few ms); call ``load.cache_clear()``
    after re-importing stations."""
    # Stations are placed at city level, so every stop in one town shares a
    # coordinate. The cheapest of them dominates the rest for any route (same
    # position, same detour), so only it can ever be chosen: drop the others.
    cheapest: dict[tuple[float, float], FuelStation] = {}
    for row in FuelStation.objects.order_by("price"):
        cheapest.setdefault((row.latitude, row.longitude), row)
    rows = tuple(cheapest.values())
    lat = np.array([r.latitude for r in rows])
    lon = np.array([r.longitude for r in rows])
    price = np.array([float(r.price) for r in rows])
    return StationIndex(rows, to_unit_xyz(lat, lon), price)
