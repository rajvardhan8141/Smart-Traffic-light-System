"""Create tables, seed admin user, default settings and demo history.
Run:  python -m database.init_db   (add --reset to wipe and recreate)"""
import datetime as dt
import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from werkzeug.security import generate_password_hash
import config
from database import models as m
from traffic_management.intersection_simulator import rush_hour_factor, ROAD_BIAS, MIX


def level_for_hourly(total):
    return "LOW" if total < 150 else "MEDIUM" if total < 350 else "HIGH" if total < 550 else "VERY HIGH"


def seed_sample_history(days=7):
    """Synthetic (clearly flagged is_sample=True) history so analytics are not empty."""
    s = m.Session()
    if s.query(m.TrafficHistory).count():
        return
    rnd = random.Random(42)
    today = dt.datetime.now().replace(minute=0, second=0, microsecond=0)
    for d in range(days, 0, -1):
        for h in range(24):
            ts = (today - dt.timedelta(days=d)).replace(hour=h)
            for road in config.ROADS:
                total = int(900 * ROAD_BIAS[road] * rush_hour_factor(h) * rnd.uniform(0.8, 1.2) / 3)
                parts = {k: int(total * v) for k, v in MIX.items()}
                s.add(m.TrafficHistory(ts=ts, road=road, cars=parts["car"], motorcycles=parts["motorcycle"],
                                       buses=parts["bus"], trucks=parts["truck"], total=sum(parts.values()),
                                       avg_score=min(1, sum(parts.values()) / 700.0),
                                       level=level_for_hourly(sum(parts.values())), is_sample=True))
    s.commit()


def init_db(reset=False, uri=None):
    if reset and os.path.exists(config.DB_PATH):
        os.remove(config.DB_PATH)
    m.init_engine(uri or config.DB_URI)
    s = m.Session()
    if not s.query(m.User).filter_by(username="admin").first():
        s.add(m.User(username="admin", password_hash=generate_password_hash("admin123"), role="admin"))
    for k, v in config.DEFAULT_SETTINGS.items():
        if not s.get(m.SystemSetting, k):
            s.add(m.SystemSetting(key=k, value=json.dumps(v)))
    s.commit()
    seed_sample_history()
    return s


if __name__ == "__main__":
    init_db(reset="--reset" in sys.argv)
    print("Database ready:", config.DB_PATH)
