from datetime import datetime

from sqlalchemy import (JSON, Boolean, Column, DateTime, Float, ForeignKey,
                        Integer, String, Text, create_engine)
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL

_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base = declarative_base()


class SimSnapshot(Base):
    """One row every few simulated seconds - the source for charts and reports."""
    __tablename__ = "sim_snapshots"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    run_id = Column(String(32), index=True)
    mode = Column(String(16), index=True)
    sim_time = Column(Float)
    counts = Column(JSON)          # {"N": 12, ...}
    queues = Column(JSON)          # {"N": 5, ...}
    waits = Column(JSON)           # longest wait per approach, seconds
    total_vehicles = Column(Integer)
    total_queue = Column(Integer)
    avg_wait = Column(Float)
    throughput = Column(Integer)   # vehicles that finished their trip since last row
    co2_g = Column(Float)          # grams emitted since last row
    fuel_ml = Column(Float)


class SimEvent(Base):
    """Audit trail: mode changes, manual commands, timing changes."""
    __tablename__ = "sim_events"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    kind = Column(String(32), index=True)
    detail = Column(Text)


class EmergencyEvent(Base):
    __tablename__ = "emergency_events"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    vehicle_id = Column(String(64))
    vehicle_type = Column(String(32), index=True)
    priority = Column(Integer)
    approach = Column(String(2))
    movement = Column(String(16))
    mode = Column(String(16))
    detected_at = Column(Float)    # sim time
    cleared_at = Column(Float)
    clearance_seconds = Column(Float)


class Video(Base):
    __tablename__ = "videos"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    original_name = Column(String(255))
    stored_name = Column(String(255))
    location = Column(String(255), default="")
    status = Column(String(16), default="queued", index=True)   # queued / processing / done / failed
    progress = Column(Float, default=0)
    duration = Column(Float, default=0)
    fps = Column(Float, default=0)
    width = Column(Integer, default=0)
    height = Column(Integer, default=0)
    summary = Column(JSON, default=dict)
    error = Column(Text, default="")


class Incident(Base):
    __tablename__ = "incidents"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    video_id = Column(Integer, ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    type = Column(String(32), index=True)   # no_helmet / crowd / crowd_blockage / accident / fight / obstruction / priority_vehicle
    timestamp = Column(Float)               # seconds into the video
    confidence = Column(Float)
    track_id = Column(Integer)
    plate_text = Column(String(32), default="", index=True)
    image = Column(String(255), default="")
    clip = Column(String(255), default="")
    details = Column(JSON, default=dict)
    reviewed = Column(Boolean, default=False)


class VehicleRecord(Base):
    """One row per tracked vehicle: captured image plus plate when readable."""
    __tablename__ = "vehicle_records"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    video_id = Column(Integer, ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    track_id = Column(Integer)
    vehicle_type = Column(String(24), index=True)
    first_seen = Column(Float)
    last_seen = Column(Float)
    image = Column(String(255), default="")
    plate_text = Column(String(32), default="", index=True)
    plate_confidence = Column(Float, default=0)
    plate_image = Column(String(255), default="")


def init_db():
    Base.metadata.create_all(engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
