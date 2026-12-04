import numpy as np
import pytest
from django.core.cache import cache

from routing.models import FuelStation
from routing.services import http, stations


def encode_polyline(points, precision=6) -> str:
    """Reference encoder, so decoding is tested against an independent implementation."""
    out, prev = [], (0, 0)
    for lat, lon in points:
        cur = (round(lat * 10**precision), round(lon * 10**precision))
        for d in (cur[0] - prev[0], cur[1] - prev[1]):
            d = ~(d << 1) if d < 0 else d << 1
            while d >= 0x20:
                out.append(chr((0x20 | (d & 0x1F)) + 63))
                d >>= 5
            out.append(chr(d + 63))
        prev = cur
    return "".join(out)


@pytest.fixture(autouse=True)
def _isolation():
    cache.clear()
    stations.load.cache_clear()
    yield
    stations.load.cache_clear()


@pytest.fixture
def fake_osrm(monkeypatch):
    """Stand-in for the OSRM server: a straight line, ~1.2x road factor. Records every call."""
    calls = []

    def fake_get_json(url, params=None, *, service):
        http.calls.set(http.calls.get() + 1)
        calls.append((service, url))
        assert service == "OSRM routing", f"unexpected upstream call to {service}"
        coords = url.rsplit("/", 1)[1]
        (lon1, lat1), (lon2, lat2) = (map(float, c.split(",")) for c in coords.split(";"))
        line = np.column_stack([np.linspace(lat1, lat2, 200), np.linspace(lon1, lon2, 200)])
        from routing.services.geo import cumulative_miles

        miles = cumulative_miles(line)[-1] * 1.2
        return {
            "code": "Ok",
            "routes": [{"geometry": encode_polyline(line), "distance": miles * 1609.344, "duration": miles / 60 * 3600}],
        }

    monkeypatch.setattr(http, "get_json", fake_get_json)
    return calls


@pytest.fixture
def corridor_stations(db):
    """Stations every ~100 mi along a Dallas -> Atlanta-ish line, one cheap pocket, one decoy far away."""
    rows = [
        ("A", "Shreveport", "LA", 32.52, -93.75, "3.50"),
        ("B", "Monroe", "LA", 32.51, -92.12, "3.20"),
        ("C", "Jackson", "MS", 32.30, -90.18, "3.45"),
        ("D", "Meridian", "MS", 32.36, -88.70, "3.10"),
        ("E", "Birmingham", "AL", 33.52, -86.80, "3.30"),
        ("Z", "Seattle", "WA", 47.6, -122.3, "1.00"),  # cheapest in the file but nowhere near the route
    ]
    for i, (name, city, st, lat, lon, price) in enumerate(rows, 1):
        FuelStation.objects.create(
            opis_id=i, name=name, address="I-20", city=city, state=st, latitude=lat, longitude=lon, price=price
        )
