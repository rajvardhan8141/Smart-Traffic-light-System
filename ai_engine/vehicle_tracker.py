"""Lightweight multi-object tracker (IoU + centroid association, ByteTrack-style
two-stage matching of high/low confidence boxes is approximated by greedy IoU)."""
from collections import Counter


def iou(a, b):
    ix1, iy1, ix2, iy2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def center(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


class Track:
    def __init__(self, tid, det):
        self.id, self.bbox, self.votes = tid, det["bbox"], Counter({det["cls"]: 1})
        self.hits, self.missed = 1, 0
        self.prev_c = self.cur_c = center(det["bbox"])
        self.counted = False

    @property
    def cls(self):
        return self.votes.most_common(1)[0][0]

    def update(self, det):
        self.bbox = det["bbox"]
        self.votes[det["cls"]] += 1
        self.hits += 1
        self.missed = 0
        self.prev_c, self.cur_c = self.cur_c, center(det["bbox"])


class VehicleTracker:
    def __init__(self, iou_thr=0.2, max_missed=8, min_hits=2, max_dist=80):
        self.iou_thr, self.max_missed, self.min_hits, self.max_dist = iou_thr, max_missed, min_hits, max_dist
        self.tracks, self.next_id = [], 1

    def update(self, dets):
        pairs = []
        for ti, t in enumerate(self.tracks):
            for di, d in enumerate(dets):
                o = iou(t.bbox, d["bbox"])
                c1, c2 = t.cur_c, center(d["bbox"])
                dist = ((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2) ** 0.5
                if o >= self.iou_thr or dist <= self.max_dist:
                    pairs.append((-(o + 1.0 / (1 + dist)), ti, di))
        pairs.sort()
        used_t, used_d = set(), set()
        for _, ti, di in pairs:
            if ti in used_t or di in used_d:
                continue
            self.tracks[ti].update(dets[di])
            used_t.add(ti)
            used_d.add(di)
        for ti, t in enumerate(self.tracks):
            if ti not in used_t:
                t.missed += 1
        for di, d in enumerate(dets):
            if di not in used_d:
                self.tracks.append(Track(self.next_id, d))
                self.next_id += 1
        self.tracks = [t for t in self.tracks if t.missed <= self.max_missed]
        return [t for t in self.tracks if t.hits >= self.min_hits and t.missed == 0]
