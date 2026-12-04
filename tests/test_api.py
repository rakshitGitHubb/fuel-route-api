import json

import pytest
from django.urls import reverse

from routing.services import geocoding, http
from routing.services.errors import InvalidInput, LocationNotFound

pytestmark = pytest.mark.django_db
DALLAS_ATL = {"start": "Dallas, TX", "finish": "Atlanta, GA"}


def get(client, **params):
    return client.get(reverse("route-api"), params)


def test_happy_path_returns_route_stops_and_cost(client, fake_osrm, corridor_stations):
    resp = get(client, **DALLAS_ATL)
    body = resp.json()
    assert resp.status_code == 200
    assert body["route"]["geometry"]["type"] == "LineString"
    fuel = body["fuel"]
    assert fuel["stops"], "an 800+ mile trip on a 500 mile tank needs fuel"
    assert fuel["total_cost"] == pytest.approx(sum(s["cost"] for s in fuel["stops"]), abs=0.05)
    assert all(s["city"] != "Seattle" for s in fuel["stops"])  # off-corridor decoy ignored
    # Starting full, you buy exactly the shortfall.
    assert fuel["gallons_purchased"] == pytest.approx(fuel["gallons_needed"] - 50, abs=0.1)
    assert body["meta"]["external_api_calls"] == 1


def test_stops_are_in_route_order_within_range(client, fake_osrm, corridor_stations):
    stops = get(client, **DALLAS_ATL).json()["fuel"]["stops"]
    miles = [s["mile_marker"] for s in stops]
    assert miles == sorted(miles)
    assert miles[0] <= 500 and all(b - a <= 500 for a, b in zip(miles, miles[1:]))


def test_second_identical_request_makes_zero_upstream_calls(client, fake_osrm, corridor_stations):
    get(client, **DALLAS_ATL)
    again = get(client, **DALLAS_ATL).json()
    assert len(fake_osrm) == 1 and again["meta"]["external_api_calls"] == 0


def test_post_json_equivalent_to_get(client, fake_osrm, corridor_stations):
    via_post = client.post(reverse("route-api"), json.dumps(DALLAS_ATL), content_type="application/json").json()
    assert via_post["fuel"] == get(client, **DALLAS_ATL).json()["fuel"]


def test_empty_tank_start_buys_the_whole_trip(client, fake_osrm, corridor_stations):
    body = get(client, start_tank_percent=0, **{"start": "Shreveport, LA", "finish": "Birmingham, AL"}).json()
    assert body["fuel"]["gallons_purchased"] == pytest.approx(body["fuel"]["gallons_needed"], abs=1.5)  # minus the ~1 gal reserve


def test_short_trip_needs_no_stops(client, fake_osrm, corridor_stations):
    body = get(client, start="Shreveport, LA", finish="Jackson, MS").json()
    assert body["fuel"]["stops"] == [] and body["fuel"]["total_cost"] == 0


def test_coordinates_input_skips_geocoding(client, fake_osrm, corridor_stations):
    resp = get(client, start="32.78,-96.80", finish="33.75,-84.39")
    assert resp.status_code == 200 and len(fake_osrm) == 1


@pytest.mark.parametrize(
    "params, status",
    [
        ({"start": "Dallas, TX"}, 400),
        ({"start": "Dallas, TX", "finish": "50,-100"}, 400),  # Canada
        ({"start": "Dallas, TX", "finish": "Atlanta, GA", "start_tank_percent": "150"}, 400),
        ({"start": "Dallas, TX", "finish": "Atlanta, GA", "start_tank_percent": "abc"}, 400),
    ],
)
def test_validation_errors(client, fake_osrm, corridor_stations, params, status):
    resp = get(client, **params)
    assert resp.status_code == status and "error" in resp.json()


def test_unfuelable_gap_is_422(client, fake_osrm, db):
    resp = get(client, start="Seattle, WA", finish="Miami, FL")  # no stations loaded at all
    assert resp.status_code == 422 and "corridor_miles_tried" in resp.json()


def test_upstream_failure_is_502(client, monkeypatch, corridor_stations):
    from routing.services.errors import UpstreamError

    def boom(*a, **k):
        raise UpstreamError("OSRM routing is unreachable")

    monkeypatch.setattr(http, "get_json", boom)
    assert get(client, **DALLAS_ATL).status_code == 502


def test_map_page_renders(client, fake_osrm, corridor_stations):
    resp = client.get(reverse("route-map"), DALLAS_ATL)
    assert resp.status_code == 200 and b"leaflet" in resp.content.lower()


def test_method_not_allowed(client):
    assert client.delete(reverse("route-api")).status_code == 405


class TestGeocoding:
    def test_gazetteer_needs_no_network(self, monkeypatch):
        monkeypatch.setattr(http, "get_json", lambda *a, **k: pytest.fail("network used"))
        for q in ["Dallas, TX", "dallas tx", "Dallas, Texas, USA", "New York, NY", "St. Louis, MO", "Saint Louis, Missouri"]:
            assert geocoding.in_usa(*[getattr(geocoding.resolve(q, "start"), a) for a in ("lat", "lon")])

    def test_free_text_falls_back_to_nominatim_once(self, monkeypatch):
        seen = []

        def fake(url, params=None, *, service):
            seen.append(service)
            return [{"lat": "38.8977", "lon": "-77.0365", "display_name": "White House"}]

        monkeypatch.setattr(http, "get_json", fake)
        loc = geocoding.resolve("1600 Pennsylvania Ave NW, Washington", "start")
        geocoding.resolve("1600 Pennsylvania Ave NW, Washington", "start")  # cached
        assert loc.label == "White House" and seen == ["Nominatim geocoder"]

    def test_unknown_place(self, monkeypatch):
        monkeypatch.setattr(http, "get_json", lambda *a, **k: [])
        with pytest.raises(LocationNotFound):
            geocoding.resolve("Nowhereville, ZZ", "finish")

    def test_blank_and_non_usa(self):
        with pytest.raises(InvalidInput):
            geocoding.resolve("  ", "start")
        with pytest.raises(InvalidInput):
            geocoding.resolve("51.5,-0.12", "start")  # London
