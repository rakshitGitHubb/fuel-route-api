import numpy as np

from routing.services.geo import (
    chord_to_miles, cumulative_miles, decode_polyline, haversine_miles, miles_to_chord, resample, simplify,
)
from tests.conftest import encode_polyline


def test_haversine_known_distance():
    # NYC -> LA great-circle is ~2445 miles.
    assert 2440 < haversine_miles(40.7128, -74.006, 34.0522, -118.2437) < 2450


def test_polyline_roundtrip_including_negative_and_large_jumps():
    pts = [(40.712153, -74.005625), (40.7, -74.1), (-33.86, 151.2), (0.0, 0.0), (89.999999, -179.999999)]
    assert np.allclose(decode_polyline(encode_polyline(pts)), pts, atol=1e-6)


def test_chord_conversion_roundtrip():
    assert np.isclose(chord_to_miles(miles_to_chord(37.5)), 37.5)


def test_resample_spacing_and_endpoints():
    pts = np.array([[40.0, -100.0], [40.0, -90.0]])
    cum = cumulative_miles(pts)
    samples, marks = resample(pts, cum, 0.5)
    assert marks[0] == 0 and np.isclose(marks[-1], cum[-1])
    assert np.all(np.diff(marks)[:-1] == 0.5)
    assert np.allclose(samples[-1], pts[-1])


def test_simplify_drops_collinear_points_but_keeps_corners():
    line = np.array([[0, 0], [0.001, 0.5], [0, 1], [0.5, 1.0], [1.0, 1.0]], dtype=float)
    assert len(simplify(line, tolerance_deg=0.01)) == 3  # the corner at (0,1) survives
    assert np.allclose(simplify(line, 0.01)[[0, -1]], line[[0, -1]])
