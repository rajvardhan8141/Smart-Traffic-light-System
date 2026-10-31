"""Per-road virtual detection zone + counting line. Each track is counted once
(track.counted) when its centroid crosses the line, preventing duplicates."""
from config import CATEGORIES, PCU


class VehicleCounter:
    def __init__(self, zone=(0.0, 0.35, 1.0, 1.0), line=0.6):
        self.zone, self.line = zone, line   # zone as fractions x1,y1,x2,y2 ; line as y fraction
        self.total = {c: 0 for c in CATEGORIES}
        self._new = {c: 0 for c in CATEGORIES}

    def zone_px(self, w, h):
        z = self.zone
        return int(z[0] * w), int(z[1] * h), int(z[2] * w), int(z[3] * h)

    def update(self, tracks, w, h):
        """Returns (in_zone_counts, occupancy 0-1)."""
        x1, y1, x2, y2 = self.zone_px(w, h)
        ly = self.line * h
        in_zone = {c: 0 for c in CATEGORIES}
        covered = 0.0
        for t in tracks:
            cx, cy = t.cur_c
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                in_zone[t.cls] += 1
                bx1, by1 = max(t.bbox[0], x1), max(t.bbox[1], y1)
                bx2, by2 = min(t.bbox[2], x2), min(t.bbox[3], y2)
                covered += max(0, bx2 - bx1) * max(0, by2 - by1)
            crossed = (t.prev_c[1] - ly) * (t.cur_c[1] - ly) < 0
            if crossed and not t.counted:
                t.counted = True
                self.total[t.cls] += 1
                self._new[t.cls] += 1
        area = max(1, (x2 - x1) * (y2 - y1))
        return in_zone, min(1.0, covered / area)

    def pop_new(self):
        n, self._new = self._new, {c: 0 for c in CATEGORIES}
        return n
