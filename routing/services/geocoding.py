"""Turn user input into coordinates, cheapest method first.

1. ``"40.71,-74.00"``      -> parsed, 0 network calls
2. ``"Dallas, TX"``        -> offline GeoNames gazetteer, 0 network calls
3. anything else (street address, landmark) -> Nominatim, 1 call, cached
"""

import hashlib
import re
from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from . import http, places
from .errors import InvalidInput, LocationNotFound

# Contiguous USA; the fuel dataset (and routable road network we care about) lives here.
USA_BBOX = (24.4, 49.5, -125.0, -66.9)  # lat_min, lat_max, lon_min, lon_max

_COORDS = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
_TRAILING_COUNTRY = re.compile(r"[,\s]+(usa|us|united states( of america)?)\s*$", re.I)
_TRAILING_ZIP = re.compile(r"\s+\d{5}(-\d{4})?\s*$")


@dataclass(frozen=True)
class Location:
    query: str
    label: str
    lat: float
    lon: float


def in_usa(lat: float, lon: float) -> bool:
    return USA_BBOX[0] <= lat <= USA_BBOX[1] and USA_BBOX[2] <= lon <= USA_BBOX[3]


def resolve(query: str, field: str) -> Location:
    query = (query or "").strip()
    if not query:
        raise InvalidInput(f"'{field}' is required.", field=field)

    if m := _COORDS.match(query):
        lat, lon = float(m[1]), float(m[2])
        loc = Location(query, f"{lat:.5f}, {lon:.5f}", lat, lon)
    elif loc := _from_gazetteer(query):
        pass
    else:
        loc = _from_nominatim(query)

    if not in_usa(loc.lat, loc.lon):
        raise InvalidInput(f"'{field}' ({loc.label}) is outside the contiguous USA.", field=field)
    return loc


def _from_gazetteer(query: str) -> Location | None:
    cleaned = _TRAILING_ZIP.sub("", _TRAILING_COUNTRY.sub("", query)).strip()
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if len(parts) == 2:
        city, state_text = parts
    elif len(parts) == 1 and " " in parts[0]:  # "Dallas TX" / "Dallas Texas"
        words = parts[0].split()
        for k in (2, 1):  # two-word states first ("New York", "West Virginia")
            if len(words) > k and places.resolve_state(" ".join(words[-k:])):
                city, state_text = " ".join(words[:-k]), " ".join(words[-k:])
                break
        else:
            return None
    else:
        return None
    state = places.resolve_state(state_text)
    if not state:
        return None
    coords = places.lookup(city, state)
    if not coords:
        return None
    return Location(query, f"{city.title()}, {state}", *coords)


def _from_nominatim(query: str) -> Location:
    key = "geocode:" + hashlib.sha1(query.lower().encode()).hexdigest()
    if (hit := cache.get(key)) is not None:
        return hit
    data = http.get_json(
        f"{settings.NOMINATIM_BASE_URL}/search",
        {"q": query, "format": "jsonv2", "countrycodes": "us", "limit": 1},
        service="Nominatim geocoder",
    )
    if not data:
        raise LocationNotFound(f"Could not find a US location matching '{query}'.", query=query)
    top = data[0]
    loc = Location(query, top.get("display_name", query), float(top["lat"]), float(top["lon"]))
    cache.set(key, loc, settings.ROUTE_CACHE_SECONDS)
    return loc
