"""SQLAlchemy models (SQLite)."""
import datetime as dt
from sqlalchemy import event, Column, Integer, String, Float, DateTime, Boolean, Text, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker, scoped_session

Base = declarative_base()
now = dt.datetime.now


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(20), default="operator")
    created_at = Column(DateTime, default=now)


class VehicleRecord(Base):
    """Vehicles counted (line crossing / arrivals) per road & category per tick."""
    __tablename__ = "vehicle_records"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, default=now, index=True)
    road = Column(String(10), index=True)
    category = Column(String(16))
    count = Column(Integer, default=1)
    source = Column(String(16), default="simulation")


class TrafficDensity(Base):
    __tablename__ = "traffic_density"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, default=now, index=True)
    road = Column(String(10), index=True)
    vehicle_count = Column(Integer)
    pcu = Column(Float)
    occupancy = Column(Float)
    score = Column(Float)
    level = Column(String(12))


class TrafficSignal(Base):
    __tablename__ = "traffic_signals"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, default=now, index=True)
    road = Column(String(10))
    state = Column(String(10))
    duration = Column(Integer)
    mode = Column(String(10))
    message = Column(String(200))


class EmergencyEvent(Base):
    __tablename__ = "emergency_events"
    id = Column(Integer, primary_key=True)
    start_ts = Column(DateTime, default=now, index=True)
    end_ts = Column(DateTime, nullable=True)
    road = Column(String(10))
    method = Column(String(16))          # manual | ai
    confidence = Column(Float, nullable=True)
    status = Column(String(12), default="ACTIVE")   # ACTIVE | CLEARED
    notes = Column(Text, default="")


class TrafficHistory(Base):
    """Hourly aggregates per road (used for analytics)."""
    __tablename__ = "traffic_history"
    id = Column(Integer, primary_key=True)
    ts = Column(DateTime, index=True)    # start of the hour
    road = Column(String(10), index=True)
    cars = Column(Integer, default=0)
    motorcycles = Column(Integer, default=0)
    buses = Column(Integer, default=0)
    trucks = Column(Integer, default=0)
    total = Column(Integer, default=0)
    avg_score = Column(Float, default=0.0)
    level = Column(String(12), default="LOW")
    is_sample = Column(Boolean, default=False)   # True = seeded demo data, not measured


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key = Column(String(64), primary_key=True)
    value = Column(Text)


_engine = None
Session = scoped_session(sessionmaker(autoflush=False, expire_on_commit=False))


def init_engine(uri):
    global _engine
    _engine = create_engine(uri, connect_args={"check_same_thread": False, "timeout": 15})

    @event.listens_for(_engine, "connect")
    def _pragmas(conn, _):          # WAL lets the engine thread write while API threads read
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()
    Session.configure(bind=_engine)
    Base.metadata.create_all(_engine)
    return _engine
