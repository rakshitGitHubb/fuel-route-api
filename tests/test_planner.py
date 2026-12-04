from functools import lru_cache

import numpy as np
import pytest

from routing.services.errors import NoFeasiblePlan
from routing.services.planner import fill_plan, plan


def cost(purchases, cpm, pen):
    return sum(p.miles_bought * cpm[p.index] + pen[p.index] for p in purchases)


def brute_force(pos, cpm, pen, total, cap, start):
    """Exhaustive DP on integer miles: the oracle the real planner must match."""
    n, P = len(pos), list(pos) + [total]

    @lru_cache(None)
    def best(k, fuel):
        if k == n:
            return 0.0
        here, res = (0 if k == -1 else P[k]), float("inf")
        for buy in range(0, cap - fuel + 1) if k >= 0 else [0]:
            c = (buy * cpm[k] + (pen[k] if buy else 0)) if k >= 0 else 0
            for m in range(k + 1, n + 1):
                if P[m] - here <= fuel + buy:
                    res = min(res, c + best(m, int(fuel + buy - (P[m] - here))))
        return res

    return best(-1, int(start))


@pytest.mark.parametrize("with_penalty", [False, True])
def test_matches_exhaustive_search(with_penalty):
    rng = np.random.default_rng(42)
    for _ in range(150):
        n, total = int(rng.integers(1, 7)), int(rng.integers(20, 70))
        cap, start = int(rng.integers(10, 25)), 0
        start = int(rng.integers(0, cap + 1))
        pos = np.sort(rng.integers(1, total, n)).astype(float)
        cpm = rng.integers(1, 9, n).astype(float)
        pen = rng.integers(0, 6, n).astype(float) * with_penalty
        want = brute_force(pos, tuple(cpm), tuple(pen), total, cap, start)
        if want == float("inf"):
            with pytest.raises(NoFeasiblePlan):
                plan(pos, cpm, pen, total, cap, start)
        else:
            assert cost(plan(pos, cpm, pen, total, cap, start), cpm, pen) == pytest.approx(want)


def test_no_purchase_when_start_tank_covers_route():
    assert plan(np.array([100.0]), np.array([0.3]), np.array([1.0]), 400, 500, 500) == []


def test_buys_only_what_is_needed_to_reach_a_cheaper_stop():
    # Empty tank at mile 100 (cheap stop at 400 is within one tank): buy only the gap.
    pos, cpm = np.array([100.0, 400.0]), np.array([0.40, 0.20])
    got = fill_plan(pos, cpm, total=600, capacity=500, start_range=100)
    assert [(p.index, round(p.miles_bought)) for p in got] == [(0, 300), (1, 200)]


def test_stop_penalty_suppresses_pointless_hops():
    # Second stop is 1 cent/gal cheaper: not worth a $5 stop on 20 gallons.
    pos, cpm = np.array([200.0, 450.0]), np.array([0.300, 0.299])
    with_pen = plan(pos, cpm, np.array([5.0, 5.0]), 700, 500, 500)
    without = plan(pos, cpm, np.array([0.0, 0.0]), 700, 500, 500)
    assert len(with_pen) == 1 and len(without) >= 1
    assert with_pen[0].index in (0, 1)


def test_infeasible_gap_reports_where():
    with pytest.raises(NoFeasiblePlan) as exc:
        plan(np.array([100.0]), np.array([0.3]), np.array([0.0]), 1000, 500, 500)
    assert exc.value.extra["mile"] == 100.0


def test_fuel_never_negative_and_arrives_with_nothing_to_spare():
    rng = np.random.default_rng(3)
    pos = np.sort(rng.uniform(1, 1900, 60))
    cpm = rng.uniform(0.28, 0.36, 60)
    got = plan(pos, cpm, np.full(60, 2.0), 2000, 500, 250)
    fuel, here = 250.0, 0.0
    for p in got:
        fuel -= pos[p.index] - here
        assert fuel >= -1e-6 and fuel == pytest.approx(p.miles_on_arrival)
        fuel, here = fuel + p.miles_bought, pos[p.index]
        assert fuel <= 500 + 1e-6
    assert fuel - (2000 - here) == pytest.approx(0, abs=1e-6)  # buys exactly what it burns


def test_station_exactly_at_the_origin_is_usable():
    got = plan(np.array([0.0]), np.array([0.3]), np.array([1.0]), 300, 500, 10)
    assert [p.index for p in got] == [0]
