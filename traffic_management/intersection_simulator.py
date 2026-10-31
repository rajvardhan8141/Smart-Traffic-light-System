"""Software traffic generator + queue model for roads without a video source.
Arrivals follow a Poisson process shaped by a time-of-day profile; vehicles
discharge only while that road has a green signal."""
import math
import random
import time
from config import CATEGORIES

MIX = {"car": 0.60, "motorcycle": 0.20, "bus": 0.07, "truck": 0.13}
ROAD_BIAS = {"North": 1.3, "South": 0.9, "East": 0.5, "West": 1.0}
BASE_RATE = 0.20      # vehicles / second / road at bias 1.0
SATURATION = 0.5      # vehicles / second discharged on green


def _poisson(lam):
    if lam <= 0:
        return 0
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= random.random()
        if p <= limit:
            return k
        k += 1


def rush_hour_factor(hour):
    """Smooth morning (8-9h) and evening (17-19h) peaks."""
    g = lambda h, c, w: math.exp(-((h - c) ** 2) / (2 * w * w))
    return 0.35 + 0.9 * g(hour, 8.5, 1.3) + 1.0 * g(hour, 18, 1.6) + 0.35 * g(hour, 13, 2)


class IntersectionSimulator:
    def __init__(self, roads, settings, seed=None):
        self.roads, self.s = roads, settings
        self.queue = {r: {c: 0 for c in CATEGORIES} for r in roads}
        self._carry = {r: 0.0 for r in roads}
        if seed is not None:
            random.seed(seed)

    def inject(self, road, n=5, category="car"):
        self.queue[road][category] += int(n)

    def step(self, dt, roads, flowing_road):
        """Advance `dt` s for the given roads. Returns {road: {cat: new arrivals}}."""
        dt *= float(self.s.get("sim_speed", 1.0))
        hour = time.localtime().tm_hour + time.localtime().tm_min / 60
        f = rush_hour_factor(hour) * float(self.s.get("demand_factor", 1.0))
        new = {}
        for r in roads:
            lam = BASE_RATE * ROAD_BIAS.get(r, 1.0) * f * dt
            n = _poisson(lam)
            arr = {c: 0 for c in CATEGORIES}
            for _ in range(n):
                c = random.choices(CATEGORIES, weights=[MIX[k] for k in CATEGORIES])[0]
                arr[c] += 1
                self.queue[r][c] += 1
            new[r] = arr
            if r == flowing_road:
                self._carry[r] += SATURATION * dt
                while self._carry[r] >= 1:
                    self._carry[r] -= 1
                    avail = [c for c in CATEGORIES if self.queue[r][c] > 0]
                    if not avail:
                        self._carry[r] = 0
                        break
                    self.queue[r][random.choice(avail)] -= 1
        return new

    def counts(self, road):
        return dict(self.queue[road])
