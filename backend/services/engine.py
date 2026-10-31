"""TrafficEngine: ties together sources (video or simulation), detection,
density, the signal controller, persistence and live broadcasting."""
import logging
import os
import threading
import time
import datetime as dt
import cv2
import numpy as np

import config
from config import ROADS, CATEGORIES
from ai_engine.vehicle_detector import VehicleDetector
from ai_engine.emergency_detector import EmergencyDetector
from ai_engine.video_worker import VideoWorker, COLORS
from traffic_management.density_calculator import DensityCalculator
from traffic_management.signal_controller import SignalController
from traffic_management.intersection_simulator import IntersectionSimulator

log = logging.getLogger("engine")
SIZES = {"motorcycle": (12, 26), "car": (26, 46), "truck": (30, 66), "bus": (32, 84)}


class TrafficEngine:
    def __init__(self, settings, repo=None, emit=None):
        self.s, self.repo, self.emit = settings, repo, emit
        self.density = DensityCalculator(settings)
        self.controller = SignalController(settings, ROADS)
        self.sim = IntersectionSimulator(ROADS, settings)
        self.workers, self.source_info = {}, {r: {"type": "simulation", "error": ""} for r in ROADS}
        self.cumulative = {r: {c: 0 for c in CATEGORIES} for r in ROADS}
        self.dens = {r: self.density.update(r, {}, 0) for r in ROADS}
        self.pending = {r: {c: 0 for c in CATEGORIES} for r in ROADS}
        self.hour_acc, self.ticks = {}, 0
        self.emergency_event_id, self.emergency_detector = None, None
        self.db_ok, self.db_error = repo is not None, ""
        self.started, self.lock, self._stop = time.time(), threading.RLock(), threading.Event()
        self.thread = None
        self.refresh_emergency_detector()
        self.apply_sources()

    # ---- lifecycle ---------------------------------------------------------
    def start(self):
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self._stop.set()
        for w in self.workers.values():
            w.stop()

    def _loop(self):
        while not self._stop.is_set():
            t0 = time.time()
            try:
                self.tick(1.0)
                if self.emit:
                    self.emit(self.state())
            except Exception:
                log.exception("tick failed")
            time.sleep(max(0.05, 1.0 - (time.time() - t0)))

    # ---- sources -----------------------------------------------------------
    def refresh_emergency_detector(self):
        self.emergency_detector = EmergencyDetector(self.s.get("emergency_model_path", ""))

    def apply_sources(self):
        for road in ROADS:
            typ, path = self.s.get(f"source_{road}", "simulation"), self.s.get(f"path_{road}", "")
            self.set_source(road, typ, path, persist=False)

    def set_source(self, road, typ, path="", persist=True):
        with self.lock:
            old = self.workers.pop(road, None)
            if old:
                old.stop()
            self.source_info[road] = {"type": typ, "error": ""}
            if typ in ("file", "webcam"):
                if typ == "file" and not os.path.isfile(path):
                    self.source_info[road] = {"type": "simulation", "error": "Video file not found - using simulation"}
                else:
                    w = VideoWorker(road, typ, path, VehicleDetector(self.s["yolo_model"], self.s["confidence"],
                                    self.s["min_blob_area"]), self.s, self.emergency_detector,
                                    self.trigger_ai_emergency, int(self.s.get("webcam_index", 0)))
                    self.workers[road] = w
                    w.start()
            if persist and self.repo:
                self._db(self.repo.save_settings, {f"source_{road}": typ, f"path_{road}": path})
            self.s[f"source_{road}"], self.s[f"path_{road}"] = typ, path

    def apply_settings(self, new):
        with self.lock:
            self.s.update(new)
            if "emergency_model_path" in new:
                self.refresh_emergency_detector()

    def _live_worker(self, road):
        w = self.workers.get(road)
        if w is None:
            return None
        if w.error and not w.online:
            self.source_info[road] = {"type": "simulation", "error": w.error + " - using simulation"}
            self.workers.pop(road, None)
            return None
        return w if w.online else None

    # ---- main tick ---------------------------------------------------------
    def tick(self, dt_s=1.0):
        with self.lock:
            c = self.controller
            live = {r: self._live_worker(r) for r in ROADS}
            sim_roads = [r for r in ROADS if live[r] is None]
            flowing = c.active if c.phase == "GREEN" else None
            arrivals = self.sim.step(dt_s, sim_roads, flowing)
            scores, pcus, hour = {}, {}, dt.datetime.now().replace(minute=0, second=0, microsecond=0)
            for r in ROADS:
                if live[r]:
                    counts, occ = live[r].snapshot()
                    new = live[r].counter.pop_new()
                else:
                    counts, occ, new = self.sim.counts(r), None, arrivals[r]
                d = self.dens[r] = self.density.update(r, counts, occ)
                d["counts"] = counts
                scores[r], pcus[r] = d["score"], d["pcu"]
                for k in CATEGORIES:
                    self.cumulative[r][k] += new.get(k, 0)
                    self.pending[r][k] += new.get(k, 0)
                acc = self.hour_acc.setdefault((hour, r), {"counts": {k: 0 for k in CATEGORIES}, "sum": 0.0, "n": 0})
                for k in CATEGORIES:
                    acc["counts"][k] += new.get(k, 0)
                acc["sum"] += d["score"]; acc["n"] += 1
            c.tick(dt_s, scores, pcus)
            if self.emergency_event_id and not c.emergency:
                self._db(self.repo.clear_emergency, self.emergency_event_id)
                self.emergency_event_id = None
            self.ticks += 1
            if self.ticks % 10 == 0:
                self._persist(hour)
            elif c.events and self.repo:
                for ev in c.drain_events():
                    self._db(self.repo.add_signal_event, ev)

    def _persist(self, hour):
        if not self.repo:
            return
        for r in ROADS:
            src = self.source_info[r]["type"] if not self._live_worker_cached(r) else "video"
            self._db(self.repo.add_vehicle_counts, r, self.pending[r], src)
            self.pending[r] = {k: 0 for k in CATEGORIES}
            self._db(self.repo.add_density, r, self.dens[r])
            acc = self.hour_acc.get((hour, r))
            if acc:
                avg = acc["sum"] / max(1, acc["n"])
                self._db(self.repo.upsert_history, hour, r, acc["counts"], round(avg, 3), self.density.level_for(avg))
        for ev in self.controller.drain_events():
            self._db(self.repo.add_signal_event, ev)
        self.hour_acc = {k: v for k, v in self.hour_acc.items() if k[0] == hour}

    def _live_worker_cached(self, r):
        w = self.workers.get(r)
        return bool(w and w.online)

    def _db(self, fn, *a):
        try:
            out = fn(*a)
            self.db_ok = True
            return out
        except Exception as e:
            self.repo.rollback()
            self.db_ok, self.db_error = False, f"{type(e).__name__}: {e}"
            log.error("DB error: %s", self.db_error)
            return None

    # ---- emergency ---------------------------------------------------------
    def trigger_emergency(self, road, method="manual", confidence=None):
        with self.lock:
            if self.controller.emergency and self.controller.emergency["road"] == road:
                return self.emergency_event_id
            if self.emergency_event_id and self.repo:
                self._db(self.repo.clear_emergency, self.emergency_event_id)
            self.controller.activate_emergency(road, method, confidence)
            self.emergency_event_id = self._db(self.repo.start_emergency, road, method, confidence) if self.repo else None
            return self.emergency_event_id

    def trigger_ai_emergency(self, road, confidence):
        self.trigger_emergency(road, "ai", confidence)

    def clear_emergency(self):
        with self.lock:
            self.controller.clear_emergency()
            if self.emergency_event_id and self.repo:
                self._db(self.repo.clear_emergency, self.emergency_event_id)
            self.emergency_event_id = None

    # ---- state / frames ------------------------------------------------------
    def state(self):
        with self.lock:
            snap = self.controller.snapshot()
            roads = {}
            for r in ROADS:
                d = self.dens[r]
                roads[r] = {"counts": d.get("counts", {}), "total": d["total"], "pcu": d["pcu"], "score": d["score"],
                            "level": d["level"], "occupancy": d["occupancy"], "signal": snap["signals"][r],
                            "wait": snap["wait"][r], "cumulative": dict(self.cumulative[r]),
                            "cumulative_total": sum(self.cumulative[r].values()),
                            "source": dict(self.source_info[r]), "online": self._live_worker_cached(r)}
            cats = {k: sum(self.cumulative[r][k] for r in ROADS) for k in CATEGORIES}
            worst = max(ROADS, key=lambda r: self.dens[r]["score"])
            return {"ts": time.time(), "signal": snap, "roads": roads, "totals": cats,
                    "total_vehicles": sum(cats.values()),
                    "overall_level": self.dens[worst]["level"], "busiest_road": worst,
                    "system": {"status": "ONLINE", "uptime": int(time.time() - self.started),
                               "detector": "YOLO" if any(getattr(w.detector, "backend", "") == "yolo" for w in self.workers.values()) else "Motion fallback / simulation",
                               "emergency_ai": self.emergency_detector.available,
                               "emergency_ai_reason": self.emergency_detector.reason,
                               "db_ok": self.db_ok, "db_error": self.db_error}}

    def frame_jpeg(self, road):
        w = self.workers.get(road)
        if w:
            with w.lock:
                if w.jpeg:
                    return w.jpeg
        return self._render_sim(road)

    def _render_sim(self, road):
        img = np.full((360, 640, 3), 60, np.uint8)
        cv2.rectangle(img, (170, 0), (470, 360), (95, 95, 95), -1)
        for y in range(0, 360, 40):
            cv2.line(img, (320, y), (320, y + 20), (225, 225, 225), 2)
        cv2.line(img, (170, 60), (470, 60), (255, 255, 255), 4)
        sig = self.controller.signal_of(road)
        col = {"GREEN": (80, 200, 80), "YELLOW": (0, 200, 255), "RED": (60, 60, 230)}[sig]
        cv2.circle(img, (520, 40), 16, col, -1)
        lanes, rows = [205, 285, 355, 430], [70, 70, 70, 70]
        with self.lock:
            q = [k for k in ("bus", "truck", "car", "motorcycle") for _ in range(self.sim.queue[road][k])]
        for i, k in enumerate(q[:40]):
            ln = i % 4
            w, h = SIZES[k]
            y = rows[ln]
            if y + h > 350:
                continue
            cv2.rectangle(img, (lanes[ln] - w // 2, y), (lanes[ln] + w // 2, y + h), COLORS[k], -1)
            rows[ln] += h + 8
        cv2.putText(img, f"{road} - SIMULATED queue ({len(q)} waiting) | signal {sig}", (8, 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return buf.tobytes()
