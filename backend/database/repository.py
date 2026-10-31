"""CRUD + reporting helpers. All functions are safe to call from any thread."""
import datetime as dt
import json
from sqlalchemy import func
from database import models as m
import config


def _s():
    return m.Session()


def rollback():
    try:
        m.Session.rollback()
    except Exception:
        pass


# ---- settings ---------------------------------------------------------
def load_settings():
    s = _s()
    out = dict(config.DEFAULT_SETTINGS)
    for row in s.query(m.SystemSetting).all():
        try:
            out[row.key] = json.loads(row.value)
        except ValueError:
            pass
    return out


def save_settings(values):
    s = _s()
    for k, v in values.items():
        if k not in config.DEFAULT_SETTINGS:
            continue
        row = s.get(m.SystemSetting, k)
        if row:
            row.value = json.dumps(v)
        else:
            s.add(m.SystemSetting(key=k, value=json.dumps(v)))
    s.commit()


# ---- writes -----------------------------------------------------------
def add_vehicle_counts(road, counts, source):
    s = _s()
    for cat, n in counts.items():
        if n:
            s.add(m.VehicleRecord(road=road, category=cat, count=n, source=source))
    s.commit()


def add_density(road, d):
    s = _s()
    s.add(m.TrafficDensity(road=road, vehicle_count=d["total"], pcu=d["pcu"], occupancy=d["occupancy"],
                           score=d["score"], level=d["level"]))
    s.commit()


def add_signal_event(ev):
    s = _s()
    s.add(m.TrafficSignal(road=ev["road"], state=ev["phase"], duration=ev["duration"], mode=ev["mode"],
                          message=ev["message"][:200]))
    s.commit()


def start_emergency(road, method, confidence=None, notes=""):
    s = _s()
    e = m.EmergencyEvent(road=road, method=method, confidence=confidence, notes=notes)
    s.add(e)
    s.commit()
    return e.id


def clear_emergency(event_id=None):
    s = _s()
    q = s.query(m.EmergencyEvent).filter_by(status="ACTIVE")
    if event_id:
        q = q.filter_by(id=event_id)
    for e in q.all():
        e.status, e.end_ts = "CLEARED", dt.datetime.now()
    s.commit()


def upsert_history(hour_ts, road, counts, avg_score, level):
    s = _s()
    row = s.query(m.TrafficHistory).filter_by(ts=hour_ts, road=road, is_sample=False).first()
    if not row:
        row = m.TrafficHistory(ts=hour_ts, road=road, is_sample=False)
        s.add(row)
    row.cars, row.motorcycles = counts["car"], counts["motorcycle"]
    row.buses, row.trucks = counts["bus"], counts["truck"]
    row.total = sum(counts.values())
    row.avg_score, row.level = avg_score, level
    s.commit()


# ---- reads / CRUD -----------------------------------------------------
def emergency_history(limit=50):
    rows = _s().query(m.EmergencyEvent).order_by(m.EmergencyEvent.id.desc()).limit(limit).all()
    return [{"id": e.id, "road": e.road, "method": e.method, "confidence": e.confidence, "status": e.status,
             "start": e.start_ts.strftime("%Y-%m-%d %H:%M:%S"),
             "end": e.end_ts.strftime("%Y-%m-%d %H:%M:%S") if e.end_ts else None, "notes": e.notes} for e in rows]


def signal_history(limit=50):
    rows = _s().query(m.TrafficSignal).order_by(m.TrafficSignal.id.desc()).limit(limit).all()
    return [{"ts": r.ts.strftime("%H:%M:%S"), "road": r.road, "state": r.state, "duration": r.duration,
             "mode": r.mode, "message": r.message} for r in rows]


def history_records(date=None, road=None, limit=500):
    q = _s().query(m.TrafficHistory)
    if date:
        d0 = dt.datetime.strptime(date, "%Y-%m-%d")
        q = q.filter(m.TrafficHistory.ts >= d0, m.TrafficHistory.ts < d0 + dt.timedelta(days=1))
    if road:
        q = q.filter_by(road=road)
    rows = q.order_by(m.TrafficHistory.ts.desc()).limit(limit).all()
    return [{"ts": r.ts.strftime("%Y-%m-%d %H:00"), "road": r.road, "cars": r.cars, "motorcycles": r.motorcycles,
             "buses": r.buses, "trucks": r.trucks, "total": r.total, "level": r.level,
             "sample": bool(r.is_sample)} for r in rows]


def analytics():
    s = _s()
    H = m.TrafficHistory
    hourly = {h: 0 for h in range(24)}
    daily, cats, roads, level_counts = {}, {"car": 0, "motorcycle": 0, "bus": 0, "truck": 0}, {r: 0 for r in config.ROADS}, {}
    rows = s.query(H).all()
    ndays = len({r.ts.date() for r in rows}) or 1
    for r in rows:
        hourly[r.ts.hour] += r.total
        daily[r.ts.strftime("%Y-%m-%d")] = daily.get(r.ts.strftime("%Y-%m-%d"), 0) + r.total
        cats["car"] += r.cars; cats["motorcycle"] += r.motorcycles; cats["bus"] += r.buses; cats["truck"] += r.trucks
        roads[r.road] = roads.get(r.road, 0) + r.total
        level_counts.setdefault(r.road, {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "VERY HIGH": 0})[r.level] += 1
    avg_hourly = {h: round(v / ndays) for h, v in hourly.items()}
    peaks = sorted(avg_hourly.items(), key=lambda kv: -kv[1])[:3]
    days = sorted(daily)[-14:]
    return {"hourly": avg_hourly, "daily": {d: daily[d] for d in days}, "categories": cats, "roads": roads,
            "congestion": level_counts, "peak_hours": [{"hour": f"{h:02d}:00", "avg_vehicles": v} for h, v in peaks],
            "includes_sample_data": bool(s.query(H).filter_by(is_sample=True).count())}


def list_users():
    return [{"id": u.id, "username": u.username, "role": u.role} for u in _s().query(m.User).all()]


def create_user(username, password, role="operator"):
    from werkzeug.security import generate_password_hash
    s = _s()
    u = m.User(username=username, password_hash=generate_password_hash(password), role=role)
    s.add(u)
    s.commit()
    return u.id


def delete_user(uid):
    s = _s()
    u = s.get(m.User, uid)
    if not u or u.username == "admin":
        return False
    s.delete(u)
    s.commit()
    return True
