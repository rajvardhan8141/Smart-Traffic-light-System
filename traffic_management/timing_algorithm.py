"""Adaptive timing: which road next, and for how long (with anti-starvation)."""


class TimingAlgorithm:
    W_DEMAND, W_WAIT = 0.7, 0.3

    def __init__(self, settings, roads):
        self.s = settings
        self.roads = roads

    def priority(self, score, wait):
        wait_n = min(1.0, wait / max(1.0, float(self.s["max_wait"])))
        return self.W_DEMAND * score + self.W_WAIT * wait_n

    def rank(self, scores, waits, exclude=None):
        """Roads ordered best-first. A road waiting >= max_wait is forced first."""
        cand = [r for r in self.roads if r != exclude] or list(self.roads)
        starving = sorted([r for r in cand if waits.get(r, 0) >= self.s["max_wait"]],
                          key=lambda r: -waits[r])
        rest = sorted([r for r in cand if r not in starving],
                      key=lambda r: (-self.priority(scores.get(r, 0), waits.get(r, 0)),
                                     -waits.get(r, 0), self.roads.index(r)))
        return starving + rest

    def select_next(self, scores, waits, exclude=None):
        return self.rank(scores, waits, exclude)[0]

    def green_time(self, road, scores, pcus):
        mn, mx = self.s["min_green"], self.s["max_green"]
        total = sum(pcus.values())
        share = pcus.get(road, 0) / total if total > 0 else 0
        blend = min(1.0, 0.6 * scores.get(road, 0) + 0.4 * share)
        return int(round(mn + (mx - mn) * blend))
