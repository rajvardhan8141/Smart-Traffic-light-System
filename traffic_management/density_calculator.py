"""Traffic density: PCU-weighted count + zone occupancy + historical trend."""
from config import PCU, CATEGORIES

LEVELS = ["LOW", "MEDIUM", "HIGH", "VERY HIGH"]


class DensityCalculator:
    def __init__(self, settings, alpha=0.1):
        self.s = settings
        self.alpha = alpha
        self.history = {}  # road -> EMA of load ratio (historical component)

    def level_for(self, score):
        if score < self.s["th_low"]:
            return "LOW"
        if score < self.s["th_medium"]:
            return "MEDIUM"
        if score < self.s["th_high"]:
            return "HIGH"
        return "VERY HIGH"

    def pcu(self, counts):
        return sum(PCU[c] * counts.get(c, 0) for c in CATEGORIES)

    def update(self, road, counts, occupancy=None):
        """counts: vehicles currently in the detection zone, by category.
        occupancy: fraction (0-1) of zone area covered; estimated if None."""
        pcu = self.pcu(counts)
        ratio = min(1.0, pcu / max(1.0, float(self.s["zone_capacity_pcu"])))
        if occupancy is None:
            occupancy = ratio
        occupancy = max(0.0, min(1.0, occupancy))
        prev = self.history.get(road, ratio)
        hist = (1 - self.alpha) * prev + self.alpha * ratio
        self.history[road] = hist
        score = round(0.5 * ratio + 0.3 * occupancy + 0.2 * hist, 4)
        return {"total": int(sum(counts.get(c, 0) for c in CATEGORIES)), "pcu": round(pcu, 1),
                "occupancy": round(occupancy, 3), "history": round(hist, 3),
                "score": score, "level": self.level_for(score)}
