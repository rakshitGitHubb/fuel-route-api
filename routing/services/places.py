"""Offline US place gazetteer (GeoNames) used to geocode station cities and
simple "City, ST" user input with zero network calls."""

import csv
import gzip
import re
from functools import lru_cache
from pathlib import Path

PLACES_FILE = Path(__file__).resolve().parent.parent / "data" / "places.csv.gz"

STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR",
    "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC", "south dakota": "SD",
    "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}
STATE_CODES = set(STATE_NAMES.values())

_ABBREVIATIONS = {"saint": "st", "sainte": "ste", "mount": "mt", "fort": "ft", "north": "n", "south": "s",
                  "east": "e", "west": "w"}


def place_key(name: str) -> str:
    """Normalise a place name so 'Mc Graw', 'McGraw', 'St. Louis' and
    'Saint Louis' collapse to one key."""
    name = re.sub(r"[.'`]", "", name.lower())
    words = [_ABBREVIATIONS.get(w, w) for w in re.split(r"[^a-z0-9]+", name) if w]
    return "".join(words)


@lru_cache(maxsize=1)
def _load() -> dict[tuple[str, str], tuple[float, float]]:
    table: dict[tuple[str, str], tuple[float, float]] = {}
    with gzip.open(PLACES_FILE, "rt", encoding="utf-8", newline="") as fh:
        for key, state, lat, lon in csv.reader(fh):
            table[(key, state)] = (float(lat), float(lon))
    return table


# GeoNames files the five boroughs under "New York City".
_ALIASES = {("newyork", "NY"): "newyorkcity", ("nyc", "NY"): "newyorkcity"}


def lookup(city: str, state: str) -> tuple[float, float] | None:
    """(lat, lon) of ``city`` in the 2-letter ``state`` or None."""
    key = (place_key(city), state.upper())
    return _load().get((_ALIASES.get(key, key[0]), key[1]))


def resolve_state(text: str) -> str | None:
    text = text.strip().rstrip(".")
    if text.upper() in STATE_CODES:
        return text.upper()
    return STATE_NAMES.get(text.lower())
