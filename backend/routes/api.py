"""REST API. Every endpoint returns JSON (except the MJPEG video feed)."""
import os
import time
import cv2
import numpy as np
from flask import Blueprint, Response, current_app, jsonify, request
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

import config
from config import ROADS

bp = Blueprint("api", __name__)
ALLOWED_VIDEO = {".mp4", ".avi", ".mov", ".mkv"}


def eng():
    return current_app.config["ENGINE"]


def repo():
    r = current_app.config.get("REPO")
    if r is None:
        raise RuntimeError("Database layer unavailable")
    return r


def err(msg, code=400):
    return jsonify({"ok": False, "error": msg}), code


def road_arg(value):
    value = (value or "").strip().capitalize()
    return value if value in ROADS else None


@bp.errorhandler(Exception)
def on_error(e):
    if isinstance(e, HTTPException):
        return err(e.description, e.code)
    current_app.logger.exception("API error")
    return err(str(e), 500)


# ---- live state -----------------------------------------------------------
@bp.get("/health")
def health():
    s = eng().state()["system"]
    return jsonify({"ok": True, **s})


@bp.get("/state")
def state():
    return jsonify(eng().state())


@bp.get("/vehicles")            # vehicle counting API
def vehicles():
    s = eng().state()
    return jsonify({"total": s["total_vehicles"], "by_category": s["totals"],
                    "by_road": {r: v["cumulative"] for r, v in s["roads"].items()}})


@bp.get("/density")             # traffic density API
def density():
    s = eng().state()
    return jsonify({r: {k: v[k] for k in ("total", "pcu", "occupancy", "score", "level")} for r, v in s["roads"].items()})


@bp.post("/detect")             # vehicle detection API (single image)
def detect():
    f = request.files.get("image")
    if not f:
        return err("Upload an image in form field 'image'")
    img = cv2.imdecode(np.frombuffer(f.read(), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return err("Unreadable image")
    from ai_engine.vehicle_detector import VehicleDetector
    d = VehicleDetector(eng().s["yolo_model"], eng().s["confidence"], eng().s["min_blob_area"])
    dets = d.detect(img)
    note = "" if d.backend == "yolo" else "YOLO unavailable: motion fallback needs video, single images return no detections."
    return jsonify({"ok": True, "backend": d.backend, "note": note, "count": len(dets),
                    "detections": [{"class": x["cls"], "confidence": round(x["conf"], 3),
                                    "bbox": [round(v) for v in x["bbox"]]} for x in dets]})


# ---- signals ------------------------------------------------------------
@bp.get("/signals")
def signals():
    return jsonify(eng().state()["signal"])


@bp.post("/signals/auto")
def signals_auto():
    mode = (request.get_json(silent=True) or {}).get("mode", "auto")
    if mode not in ("auto", "manual"):
        return err("mode must be 'auto' or 'manual'")
    with eng().lock:
        eng().controller.set_mode(mode)
    return jsonify({"ok": True, "mode": mode})


@bp.post("/signals/manual")
def signals_manual():
    road = road_arg((request.get_json(silent=True) or {}).get("road"))
    if not road:
        return err("road must be one of " + ", ".join(ROADS))
    with eng().lock:
        eng().controller.request_road(road, manual=True)
    return jsonify({"ok": True, "road": road})


@bp.get("/signals/history")
def signals_history():
    return jsonify(repo().signal_history())


# ---- emergency ------------------------------------------------------------
@bp.post("/emergency/simulate")
def emergency_simulate():
    road = road_arg((request.get_json(silent=True) or {}).get("road"))
    if not road:
        return err("road must be one of " + ", ".join(ROADS))
    eid = eng().trigger_emergency(road, "manual")
    return jsonify({"ok": True, "road": road, "event_id": eid})


@bp.post("/emergency/clear")
def emergency_clear():
    eng().clear_emergency()
    return jsonify({"ok": True})


@bp.get("/emergency/status")
def emergency_status():
    s = eng().state()
    return jsonify({"emergency": s["signal"]["emergency"], "ai_available": s["system"]["emergency_ai"],
                    "ai_reason": s["system"]["emergency_ai_reason"]})


@bp.get("/emergency/history")
def emergency_history():
    return jsonify(repo().emergency_history())


@bp.post("/emergency/analyze-video")     # Method B
def emergency_analyze():
    e = eng()
    det = e.emergency_detector
    if not det.available:
        return jsonify({"ok": False, "ai_available": False, "error": det.reason}), 409
    f, road = request.files.get("video"), road_arg(request.form.get("road"))
    if not f or not road:
        return err("Provide 'video' file and 'road'")
    path = os.path.join(config.UPLOAD_DIR, "emg_" + secure_filename(f.filename or "clip.mp4"))
    f.save(path)
    cap, n, hit = cv2.VideoCapture(path), 0, None
    while n < 600 and hit is None:
        ok, fr = cap.read()
        if not ok:
            break
        n += 1
        if n % 3 == 0:
            hit = det.analyze(fr)
    cap.release()
    if hit:
        e.trigger_emergency(road, "ai", hit)
    return jsonify({"ok": True, "detected": bool(hit), "confidence": hit, "frames_analyzed": n})


# ---- sources / uploads -------------------------------------------------------
@bp.post("/source/<road>")
def set_source(road):
    road = road_arg(road)
    if not road:
        return err("unknown road", 404)
    b = request.get_json(silent=True) or {}
    typ = b.get("type")
    if typ not in ("simulation", "webcam", "file"):
        return err("type must be simulation, webcam or file")
    path = b.get("path", "")
    if typ == "file" and path and not os.path.isabs(path):
        path = os.path.join(config.BASE_DIR, path)
    eng().set_source(road, typ, path)
    return jsonify({"ok": True, "source": eng().source_info[road]})


@bp.post("/upload/<road>")
def upload(road):
    road = road_arg(road)
    f = request.files.get("video")
    if not road or not f:
        return err("Provide a road and a 'video' file")
    ext = os.path.splitext(f.filename or "")[1].lower()
    if ext not in ALLOWED_VIDEO:
        return err("Unsupported file type. Allowed: " + ", ".join(sorted(ALLOWED_VIDEO)))
    os.makedirs(config.UPLOAD_DIR, exist_ok=True)
    path = os.path.join(config.UPLOAD_DIR, f"{road.lower()}_{int(time.time())}{ext}")
    f.save(path)
    eng().set_source(road, "file", path)
    return jsonify({"ok": True, "source": eng().source_info[road]})


@bp.post("/simulation/inject")
def inject():
    b = request.get_json(silent=True) or {}
    road = road_arg(b.get("road"))
    if not road:
        return err("unknown road")
    eng().sim.inject(road, min(50, int(b.get("count", 8))), b.get("category", "car"))
    return jsonify({"ok": True})


@bp.get("/video_feed/<road>")
def video_feed(road):
    road = road_arg(road)
    if not road:
        return err("unknown road", 404)

    engine = eng()   # captured now: the generator runs after the request context ends

    def gen():
        while True:
            jpg = engine.frame_jpeg(road)
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
            time.sleep(0.2)
    return Response(gen(), mimetype="multipart/x-mixed-replace; boundary=frame")


# ---- analytics / history / settings / users -------------------------------------
@bp.get("/analytics")
def analytics():
    return jsonify(repo().analytics())


@bp.get("/history")
def history():
    date = request.args.get("date")
    if date:
        try:
            import datetime as _dt
            _dt.datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            return err("date must be YYYY-MM-DD")
    return jsonify(repo().history_records(date, road_arg(request.args.get("road"))))


NUMERIC_RULES = {"min_green": (5, 120), "max_green": (10, 300), "yellow": (2, 10), "all_red": (1, 10),
                 "max_wait": (30, 600), "zone_capacity_pcu": (5, 500), "confidence": (0.05, 0.95),
                 "th_low": (0.01, 0.99), "th_medium": (0.01, 0.99), "th_high": (0.01, 0.99),
                 "demand_factor": (0.1, 5), "sim_speed": (0.5, 10), "process_fps": (1, 30),
                 "emergency_max_hold": (10, 300), "webcam_index": (0, 10), "min_blob_area": (50, 5000)}


@bp.get("/settings")
def get_settings():
    return jsonify(eng().s)


@bp.post("/settings")
def post_settings():
    data = request.get_json(silent=True) or {}
    clean = {}
    for k, v in data.items():
        if k not in config.DEFAULT_SETTINGS or k.startswith(("source_", "path_")):
            continue
        if k in NUMERIC_RULES:
            try:
                v = float(v)
            except (TypeError, ValueError):
                return err(f"{k} must be a number")
            lo, hi = NUMERIC_RULES[k]
            if not lo <= v <= hi:
                return err(f"{k} must be between {lo} and {hi}")
            v = int(v) if float(v).is_integer() and not isinstance(config.DEFAULT_SETTINGS[k], float) else v
        clean[k] = v
    merged = {**eng().s, **clean}
    if merged["max_green"] < merged["min_green"]:
        return err("max_green must be >= min_green")
    if not merged["th_low"] < merged["th_medium"] < merged["th_high"]:
        return err("Density thresholds must satisfy low < medium < high")
    eng().apply_settings(clean)
    if current_app.config.get("REPO"):
        repo().save_settings(clean)
    return jsonify({"ok": True, "settings": eng().s})


@bp.get("/users")
def users():
    return jsonify(repo().list_users())


@bp.post("/users")
def users_create():
    b = request.get_json(silent=True) or {}
    if not b.get("username") or len(b.get("password", "")) < 6:
        return err("username and a password of at least 6 characters are required")
    try:
        uid = repo().create_user(b["username"], b["password"], b.get("role", "operator"))
    except Exception:
        return err("Username already exists", 409)
    return jsonify({"ok": True, "id": uid}), 201


@bp.delete("/users/<int:uid>")
def users_delete(uid):
    return jsonify({"ok": repo().delete_user(uid)})
