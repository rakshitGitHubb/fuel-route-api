"""Cost-optimal refuelling plan along a 1-D route, in two stages.

Stations sit at mile markers with a $/gallon price; the destination is a free
sentinel. Buying fuel is fractional (pump nozzle), but a *stop* is not free:
leaving the highway, queueing and rejoining costs time and fuel. Without that,
the textbook optimum hops between stations that differ by a cent, which no
driver would do. So:

1. ``choose_stops``  exact DP over (station, fuel level on arrival) on a
   1-mile fuel grid, minimising  fuel bought + a fixed dollar penalty per stop.
2. ``fill_plan``     greedy over just those stops, which is provably optimal
   for a fixed station set and yields exact fractional amounts (no grid
   rounding): buy only enough to reach the next cheaper stop, else fill up.

All distances are miles; fuel is "miles of range" (gallons * mpg), so tank size
and initial fuel are plain mile figures and prices are $/mile (= $/gal / mpg).
"""

import math
from dataclasses import dataclass

import numpy as np

from .errors import NoFeasiblePlan

EPS = 1e-6


@dataclass(frozen=True)
class Purchase:
    index: int  # index into the arrays handed to ``plan``
    miles_bought: float  # fuel bought, as miles of range
    miles_on_arrival: float  # range left in the tank when pulling in


def plan(
    pos: np.ndarray,
    cost_per_mile: np.ndarray,
    stop_cost: np.ndarray,
    total: float,
    capacity: float,
    start_range: float,
) -> list[Purchase]:
    """Purchases, in route order, of the cheapest plan.

    ``pos`` must be sorted ascending and exclude the destination. Raises
    NoFeasiblePlan if some stretch exceeds what a tank can cover.
    """
    if total <= start_range + EPS:
        return []
    chosen = choose_stops(pos, cost_per_mile, stop_cost, total, capacity, start_range)
    purchases = fill_plan(pos[chosen], cost_per_mile[chosen], total, capacity, start_range)
    return [Purchase(int(chosen[p.index]), p.miles_bought, p.miles_on_arrival) for p in purchases]


# --------------------------------------------------------------------------
# Stage 1: which stops are worth making
# --------------------------------------------------------------------------
def choose_stops(pos, cost_per_mile, stop_cost, total, capacity, start_range) -> np.ndarray:
    """Indices (ascending) of stations at which the optimal plan buys fuel."""
    n, cap = len(pos), int(capacity)
    pos = np.append(pos, total)
    levels = np.arange(cap + 1)

    inf = np.inf
    arrive = np.full((n + 1, cap + 1), inf)  # arrive[j, f]: cheapest cost to reach j holding f miles of fuel
    from_stop = np.full((n + 1, cap + 1), -2, dtype=np.int32)  # predecessor station (-1 = origin)
    from_level = np.zeros((n + 1, cap + 1), dtype=np.int16)  # fuel level it left with
    bought_from = np.zeros((n, cap + 1), dtype=np.int16)  # arrival level a leave-level was bought up from

    s0 = int(start_range)
    for j in range(n + 1):
        d = math.ceil(pos[j] - 1e-9)  # distances round *up*: never overestimate range
        if d <= s0:
            arrive[j, s0 - d], from_stop[j, s0 - d] = 0.0, -1

    for i in range(n):
        have = arrive[i]
        if not np.isfinite(have).any():
            continue
        # Leave with L miles of fuel: either as-is, or after topping up once
        # (pay the stop cost + price per mile, from the best arrival level <= L).
        shifted = have - cost_per_mile[i] * levels
        prefix_min = np.minimum.accumulate(shifted)
        best_arrival = np.maximum.accumulate(np.where(shifted == prefix_min, levels, 0))
        top_up = stop_cost[i] + cost_per_mile[i] * levels + prefix_min
        topped = top_up < have
        leave_cost = np.where(topped, top_up, have)
        bought_from[i] = np.where(topped, best_arrival, levels)

        # Drive to every station j within one tank in a single 2-D update: row j
        # takes ``leave_cost`` shifted left by d (fuel burnt getting there).
        d = np.ceil(pos[i + 1 :] - pos[i] - 1e-9).astype(int)
        d = d[: np.searchsorted(d, cap, side="right")]
        if not len(d):
            continue
        j_end = i + 1 + len(d)
        padded = np.concatenate([leave_cost, np.full(cap, inf)])
        leave_at = d[:, None] + levels[None, :]  # fuel held when leaving to arrive with each level
        candidate = padded[leave_at]
        better = candidate < arrive[i + 1 : j_end]
        arrive[i + 1 : j_end][better] = candidate[better]
        from_stop[i + 1 : j_end][better] = i
        from_level[i + 1 : j_end][better] = leave_at[better]

    final = arrive[n]
    if not np.isfinite(final).any():
        # Furthest point any tank-reachable chain got to, for a useful message.
        reached = np.flatnonzero(np.isfinite(arrive[:n]).any(axis=1))
        at = float(pos[reached.max()]) if len(reached) else 0.0
        raise NoFeasiblePlan(
            f"No fuel stop within reach after mile {at:.0f}; the vehicle can travel {capacity:.0f} miles on a tank.",
            mile=round(at, 1),
        )

    stops: list[int] = []
    j, f = n, int(final.argmin())
    while from_stop[j, f] != -1:
        i, left = int(from_stop[j, f]), int(from_level[j, f])
        arrived = int(bought_from[i, left])
        if arrived < left:  # fuel was actually bought here
            stops.append(i)
        j, f = i, arrived
    return np.array(stops[::-1], dtype=int)


# --------------------------------------------------------------------------
# Stage 2: how much to buy at each of them
# --------------------------------------------------------------------------
def _next_cheaper(price: np.ndarray) -> list[int]:
    """First later stop with a strictly lower price (monotonic stack, O(n))."""
    out = [len(price) - 1] * len(price)
    stack: list[int] = []
    for i, p in enumerate(price):
        while stack and p < price[stack[-1]]:
            out[stack.pop()] = i
        stack.append(i)
    return out


def fill_plan(pos, cost_per_mile, total, capacity, start_range) -> list[Purchase]:
    """Optimal fractional purchases for a *fixed* list of stops.

    At a stop: if a strictly cheaper stop (or the destination) is reachable on
    a full tank, buy only what is needed to get there; otherwise fill up and
    head for the cheapest stop within range.
    """
    pos = np.append(pos, total)
    price = np.append(cost_per_mile, 0.0)  # destination is cheaper than anything
    nxt, dest = _next_cheaper(price), len(pos) - 1

    def cheapest_in(here, reach, after):
        lo = after + 1  # stops are sorted, so everything after the current one lies ahead (or at mile 0)
        hi = min(int(np.searchsorted(pos, here + reach + EPS, side="right")), dest)
        if hi <= lo:
            return None
        window = price[lo:hi]
        return lo + int(np.flatnonzero(window == window.min())[-1])

    purchases: list[Purchase] = []
    here, fuel, i = 0.0, start_range, -1  # i == -1: still at the origin
    while True:
        if i == -1:  # fuel is already aboard: go to the cheapest stop in reach
            target = cheapest_in(here, fuel, -1)
        else:
            j = nxt[i]
            if pos[j] - here <= capacity + EPS:
                buy, target = max(0.0, pos[j] - here - fuel), j
            else:
                buy, target = capacity - fuel, cheapest_in(here, capacity, i)
            if target is not None and buy > EPS:
                purchases.append(Purchase(i, buy, fuel))
                fuel += buy
        if target is None:  # unreachable for stops produced by choose_stops
            raise NoFeasiblePlan("Stop list cannot cover the route.")
        fuel -= pos[target] - here
        here, i = pos[target], target
        if i == dest:
            return purchases
