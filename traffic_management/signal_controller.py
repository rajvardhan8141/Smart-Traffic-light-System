"""Signal state machine: GREEN -> YELLOW -> ALL_RED -> GREEN, with manual and
emergency overrides. Time-driven via tick(dt) so it is fully unit-testable."""
import time
from .timing_algorithm import TimingAlgorithm


class SignalController:
    def __init__(self, settings, roads):
        self.s, self.roads = settings, roads
        self.algo = TimingAlgorithm(settings, roads)
        self.mode = "auto"
        self.phase = "GREEN"
        self.active = roads[0]
        self.remaining = float(settings["min_green"])
        self.green_duration = int(settings["min_green"])
        self.elapsed_green = 0.0
        self.next_road = roads[1]
        self.pending = None            # road requested by manual/emergency
        self.emergency = None          # dict when emergency priority is active
        self.wait = {r: 0.0 for r in roads}
        self.events = []               # drained by the engine for DB logging
        self._scores, self._pcus = {}, {}

    # ---- public controls -------------------------------------------------
    def set_mode(self, mode):
        if mode not in ("auto", "manual"):
            raise ValueError("mode must be auto or manual")
        self.mode = mode
        if mode == "auto" and self.phase == "GREEN" and not self.emergency:
            self.green_duration = self.algo.green_time(self.active, self._scores, self._pcus)
            self.remaining = max(float(self.s["min_green"]), self.green_duration - self.elapsed_green)
        self._log("mode", f"mode set to {mode}")

    def request_road(self, road, manual=True):
        """Switch to `road` via a safe yellow + all-red transition."""
        if road not in self.roads:
            raise ValueError("unknown road")
        if manual:
            self.mode = "manual"
        if self.phase == "GREEN" and road == self.active:
            self.pending = None
            return
        self.pending = road
        self.next_road = road
        if self.phase == "GREEN":
            self._start_yellow()

    def activate_emergency(self, road, method="manual", confidence=None):
        if road not in self.roads:
            raise ValueError("unknown road")
        self.emergency = {"road": road, "method": method, "confidence": confidence,
                          "since": time.time(), "held": 0.0}
        self._log("emergency", f"emergency priority for {road} ({method})")
        if self.phase == "GREEN" and self.active == road:
            self.pending = None
            self.remaining = max(self.remaining, 5.0)
        else:
            self.pending = road
            self.next_road = road
            if self.phase == "GREEN":
                self._start_yellow()

    def clear_emergency(self):
        if not self.emergency:
            return
        road = self.emergency["road"]
        self.emergency = None
        self._log("emergency_clear", f"emergency cleared on {road}; returning to normal")
        if self.phase == "GREEN" and self.active == road:
            self.remaining = 0.0   # ends green through the normal yellow/all-red sequence

    # ---- engine --------------------------------------------------------
    def tick(self, dt, scores, pcus):
        self._scores, self._pcus = scores, pcus
        for r in self.roads:
            if not (self.phase == "GREEN" and r == self.active):
                self.wait[r] += dt
        if self.phase == "GREEN":
            self.elapsed_green += dt
            if self.emergency:
                self.emergency["held"] += dt
                if self.emergency["held"] > self.s["emergency_max_hold"] and self.active == self.emergency["road"]:
                    self.clear_emergency()
                elif self.active == self.emergency["road"]:
                    self.remaining = max(self.remaining, 1.0)   # hold green
                    return
            if self.mode == "auto" or self.pending:
                if not self.pending:
                    self.next_road = self.algo.select_next(scores, self.wait, exclude=self.active)
                    # gap-out: nobody left on this road but others are waiting
                    others = sum(pcus.get(r, 0) for r in self.roads if r != self.active)
                    if (self.elapsed_green >= self.s["min_green"] and
                            pcus.get(self.active, 0) == 0 and others > 0):
                        self.remaining = 0
                self.remaining -= dt
                if self.remaining <= 0:
                    self._start_yellow()
            else:
                self.remaining = float("inf")   # manual: hold until operator changes
        else:
            self.remaining -= dt
            if self.remaining <= 0:
                (self._start_all_red if self.phase == "YELLOW" else self._start_green)()

    # ---- transitions -----------------------------------------------------
    def _start_yellow(self):
        self.phase, self.remaining = "YELLOW", float(self.s["yellow"])
        if self.pending:
            self.next_road = self.pending
        else:
            self.next_road = self.algo.select_next(self._scores, self.wait, exclude=self.active)
        self._log("yellow", f"{self.active} -> YELLOW")

    def _start_all_red(self):
        self.phase, self.remaining = "ALL_RED", float(self.s["all_red"])
        self._log("all_red", "all-red clearance")

    def _start_green(self):
        road = self.pending or self.next_road
        self.pending = None
        self.active, self.phase, self.elapsed_green = road, "GREEN", 0.0
        self.wait[road] = 0.0
        if self.emergency and self.emergency["road"] == road:
            self.green_duration = int(self.s["emergency_max_hold"])
            self.remaining = float(self.green_duration)
        else:
            self.green_duration = self.algo.green_time(road, self._scores, self._pcus)
            self.remaining = float(self.green_duration)
        self.next_road = self.algo.select_next(self._scores, self.wait, exclude=road)
        self._log("green", f"{road} GREEN for {self.green_duration}s")

    def signal_of(self, road):
        if self.phase == "ALL_RED":
            return "RED"
        if road == self.active:
            return "GREEN" if self.phase == "GREEN" else "YELLOW"
        return "RED"

    def is_flowing(self, road):
        return self.phase == "GREEN" and road == self.active

    def _log(self, kind, msg):
        self.events.append({"ts": time.time(), "kind": kind, "road": self.active,
                            "phase": self.phase, "duration": self.green_duration,
                            "mode": self.mode, "message": msg})
        self.events = self.events[-200:]

    def drain_events(self):
        ev, self.events = self.events, []
        return ev

    def snapshot(self):
        rem = None if self.remaining == float("inf") else round(max(0.0, self.remaining), 1)
        return {"mode": self.mode, "phase": self.phase, "active_road": self.active,
                "remaining": rem, "green_duration": self.green_duration,
                "next_road": self.next_road, "pending": self.pending,
                "signals": {r: self.signal_of(r) for r in self.roads},
                "wait": {r: round(v) for r, v in self.wait.items()},
                "emergency": ({"active": True, **{k: v for k, v in self.emergency.items()}}
                              if self.emergency else {"active": False})}
