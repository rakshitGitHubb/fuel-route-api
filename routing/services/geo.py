"""Small, dependency-light geodesy helpers (numpy only)."""

import numpy as np

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(lat1, lon1, lat2, lon2):
    """Great-circle distance in miles; works on scalars or numpy arrays."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))


def to_unit_xyz(lat, lon) -> np.ndarray:
    """Lat/lon degrees -> points on the unit sphere, shape (n, 3).

    Euclidean (chord) distance between these is monotonic in great-circle
    distance, which lets a KD-tree answer "nearest route point" correctly.
    """
    la, lo = np.radians(np.atleast_1d(lat)), np.radians(np.atleast_1d(lon))
    return np.column_stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)])


def miles_to_chord(miles: float) -> float:
    return 2 * np.sin(miles / (2 * EARTH_RADIUS_MILES))


def chord_to_miles(chord):
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.clip(chord, 0, 2) / 2)


def decode_polyline(encoded: str, precision: int = 6) -> np.ndarray:
    """Vectorised Google/OSRM polyline decoder -> array of (lat, lon).

    A 40k-point cross-country route decodes in a couple of milliseconds
    instead of the ~50 ms a per-character Python loop needs.
    """
    chars = np.frombuffer(encoded.encode("ascii"), dtype=np.uint8).astype(np.int64) - 63
    is_last = chars < 0x20  # final 5-bit chunk of each number has no continuation bit
    group = np.concatenate(([0], np.cumsum(is_last)[:-1]))
    group_start = np.concatenate(([0], np.flatnonzero(is_last)[:-1] + 1))
    shift = 5 * (np.arange(len(chars)) - group_start[group])
    zigzag = np.bincount(group, weights=(chars & 0x1F) << shift).astype(np.int64)
    deltas = (zigzag >> 1) ^ -(zigzag & 1)
    coords = np.cumsum(deltas.reshape(-1, 2), axis=0) / 10**precision
    return coords


def cumulative_miles(points: np.ndarray) -> np.ndarray:
    """Distance along the polyline at each vertex (first vertex = 0)."""
    seg = haversine_miles(points[:-1, 0], points[:-1, 1], points[1:, 0], points[1:, 1])
    return np.concatenate(([0.0], np.cumsum(seg)))


def resample(points: np.ndarray, cum: np.ndarray, step_miles: float):
    """Interpolate the polyline at a fixed spacing so nearest-vertex lookups
    are accurate to ~step/2 even on long straight interstate segments."""
    marks = np.arange(0.0, cum[-1], step_miles)
    marks = np.append(marks, cum[-1])
    lat = np.interp(marks, cum, points[:, 0])
    lon = np.interp(marks, cum, points[:, 1])
    return np.column_stack([lat, lon]), marks


def simplify(points: np.ndarray, tolerance_deg: float = 0.0004) -> np.ndarray:
    """Douglas-Peucker (iterative, numpy) for the map geometry we return."""
    n = len(points)
    if n < 3:
        return points
    scale = np.cos(np.radians(points[:, 0].mean()))
    xy = np.column_stack([points[:, 1] * scale, points[:, 0]])
    keep = np.zeros(n, dtype=bool)
    keep[[0, n - 1]] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b, mid = xy[i], xy[j], xy[i + 1 : j]
        ab = b - a
        length = np.hypot(*ab)
        if length == 0:
            dist = np.hypot(*(mid - a).T)
        else:
            dist = np.abs(ab[0] * (mid[:, 1] - a[1]) - ab[1] * (mid[:, 0] - a[0])) / length
        k = int(dist.argmax())
        if dist[k] > tolerance_deg:
            idx = i + 1 + k
            keep[idx] = True
            stack += [(i, idx), (idx, j)]
    return points[keep]
