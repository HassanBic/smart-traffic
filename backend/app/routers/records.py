"""Records (search / filter / pagination), CSV export, analytics and reports."""
import csv
import io
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..db import (EmergencyEvent, Incident, SimEvent, SimSnapshot,
                  VehicleRecord, Video, get_db)
from ..sim.runner import manager

router = APIRouter(prefix="/api", tags=["records & analytics"])


def parse_date(value, end=False):
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value[:10])
    except ValueError:
        raise HTTPException(400, "Dates must look like 2026-01-31")
    return d + timedelta(days=1) if end else d


def media(path):
    return f"/media/{path}" if path else ""


# Each dataset: model, how to turn a row into a dict, searchable columns.
def _incident(r, names):
    return {"id": r.id, "created_at": r.created_at.isoformat() + "Z", "video_id": r.video_id,
            "video": names.get(r.video_id, ""), "type": r.type, "timestamp": r.timestamp,
            "confidence": r.confidence, "plate_text": r.plate_text, "image": media(r.image),
            "clip": media(r.clip), "details": r.details or {}, "reviewed": r.reviewed}


def _vehicle(r, names):
    return {"id": r.id, "created_at": r.created_at.isoformat() + "Z", "video_id": r.video_id,
            "video": names.get(r.video_id, ""), "track_id": r.track_id, "vehicle_type": r.vehicle_type,
            "first_seen": r.first_seen, "last_seen": r.last_seen, "image": media(r.image),
            "plate_text": r.plate_text, "plate_confidence": r.plate_confidence,
            "plate_image": media(r.plate_image)}


def _emergency(r, _):
    return {"id": r.id, "created_at": r.created_at.isoformat() + "Z", "vehicle_id": r.vehicle_id,
            "vehicle_type": r.vehicle_type, "priority": r.priority, "approach": r.approach,
            "movement": r.movement, "mode": r.mode, "detected_at": r.detected_at,
            "cleared_at": r.cleared_at, "clearance_seconds": r.clearance_seconds}


def _snapshot(r, _):
    row = {"id": r.id, "created_at": r.created_at.isoformat() + "Z", "run_id": r.run_id, "mode": r.mode,
           "sim_time": r.sim_time, "total_vehicles": r.total_vehicles, "total_queue": r.total_queue,
           "avg_wait": r.avg_wait, "throughput": r.throughput, "co2_g": r.co2_g, "fuel_ml": r.fuel_ml}
    for a in "NESW":
        row[f"count_{a}"] = (r.counts or {}).get(a, 0)
        row[f"queue_{a}"] = (r.queues or {}).get(a, 0)
    return row


def _event(r, _):
    return {"id": r.id, "created_at": r.created_at.isoformat() + "Z", "kind": r.kind, "detail": r.detail}


DATASETS = {
    "incidents": (Incident, _incident, [Incident.plate_text, Incident.type]),
    "vehicles": (VehicleRecord, _vehicle, [VehicleRecord.plate_text, VehicleRecord.vehicle_type]),
    "emergencies": (EmergencyEvent, _emergency, [EmergencyEvent.vehicle_type, EmergencyEvent.vehicle_id,
                                                 EmergencyEvent.approach]),
    "snapshots": (SimSnapshot, _snapshot, [SimSnapshot.mode, SimSnapshot.run_id]),
    "events": (SimEvent, _event, [SimEvent.kind, SimEvent.detail]),
}


def build_query(db, dataset, q, type, video_id, has_plate, date_from, date_to):
    if dataset not in DATASETS:
        raise HTTPException(404, "Unknown dataset")
    model, _, search_cols = DATASETS[dataset]
    query = db.query(model)
    if q:
        query = query.filter(or_(*[c.ilike(f"%{q.strip()}%") for c in search_cols]))
    if type:
        col = {"incidents": Incident.type, "vehicles": VehicleRecord.vehicle_type,
               "emergencies": EmergencyEvent.vehicle_type, "snapshots": SimSnapshot.mode,
               "events": SimEvent.kind}[dataset]
        query = query.filter(col.in_(type.split(",")))
    if video_id and hasattr(model, "video_id"):
        query = query.filter(model.video_id == video_id)
    if has_plate and hasattr(model, "plate_text"):
        query = query.filter(model.plate_text != "")
    if date_from:
        query = query.filter(model.created_at >= parse_date(date_from))
    if date_to:
        query = query.filter(model.created_at < parse_date(date_to, end=True))
    return query.order_by(model.id.desc())


def video_names(db):
    return dict(db.query(Video.id, Video.original_name).all())


@router.get("/records/{dataset}")
def records(dataset: str, q: str = "", type: str = "", video_id: Optional[int] = None, has_plate: bool = False,
            date_from: str = "", date_to: str = "", page: int = 1, page_size: int = 25,
            db: Session = Depends(get_db)):
    query = build_query(db, dataset, q, type, video_id, has_plate, date_from, date_to)
    total = query.count()
    page_size = max(1, min(page_size, 200))
    rows = query.offset((max(page, 1) - 1) * page_size).limit(page_size).all()
    names = video_names(db)
    return {"total": total, "page": page, "page_size": page_size,
            "items": [DATASETS[dataset][1](r, names) for r in rows]}


@router.get("/export/{dataset}.csv")
def export(dataset: str, q: str = "", type: str = "", video_id: Optional[int] = None, has_plate: bool = False,
           date_from: str = "", date_to: str = "", db: Session = Depends(get_db)):
    rows = build_query(db, dataset, q, type, video_id, has_plate, date_from, date_to).limit(100000).all()
    names = video_names(db)
    items = [DATASETS[dataset][1](r, names) for r in rows]
    buf = io.StringIO()
    if items:
        writer = csv.DictWriter(buf, fieldnames=list(items[0].keys()))
        writer.writeheader()
        writer.writerows(items)
    else:
        buf.write("no records match the selected filters\n")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{dataset}_{stamp}.csv"'})


class Review(BaseModel):
    reviewed: bool


@router.patch("/records/incidents/{incident_id}")
def review(incident_id: int, body: Review, db: Session = Depends(get_db)):
    row = db.get(Incident, incident_id)
    if not row:
        raise HTTPException(404, "Incident not found")
    row.reviewed = body.reviewed
    db.commit()
    return {"ok": True}


@router.delete("/records/incidents/{incident_id}")
def delete_incident(incident_id: int, db: Session = Depends(get_db)):
    row = db.get(Incident, incident_id)
    if row:
        db.delete(row)
        db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- analytics
def _range(query, model, date_from, date_to):
    if date_from:
        query = query.filter(model.created_at >= parse_date(date_from))
    if date_to:
        query = query.filter(model.created_at < parse_date(date_to, end=True))
    return query


def summary(db, date_from="", date_to=""):
    def grouped(model, col):
        return {k: v for k, v in _range(db.query(col, func.count()), model, date_from, date_to).group_by(col).all()}

    modes = []
    rows = _range(db.query(SimSnapshot.mode, func.count(), func.avg(SimSnapshot.avg_wait),
                           func.avg(SimSnapshot.total_queue), func.sum(SimSnapshot.throughput),
                           func.sum(SimSnapshot.co2_g), func.sum(SimSnapshot.fuel_ml),
                           func.avg(SimSnapshot.total_vehicles)),
                  SimSnapshot, date_from, date_to).group_by(SimSnapshot.mode).all()
    for mode, n, wait, queue, served, co2, fuel, veh in rows:
        hours = n * 10 / 3600
        served = served or 0
        modes.append({"mode": mode, "sim_minutes": round(n * 10 / 60, 1), "avg_wait": round(wait or 0, 1),
                      "avg_queue": round(queue or 0, 1), "served": served,
                      "throughput_per_hour": round(served / hours) if hours else 0,
                      "co2_g_per_vehicle": round((co2 or 0) / served, 1) if served else 0,
                      "fuel_ml_per_vehicle": round((fuel or 0) / served, 1) if served else 0,
                      "avg_vehicles": round(veh or 0, 1)})
    em = _range(db.query(func.count(), func.avg(EmergencyEvent.clearance_seconds)), EmergencyEvent,
                date_from, date_to).one()
    vq = _range(db.query(VehicleRecord), VehicleRecord, date_from, date_to)
    per_day = _range(db.query(func.date(Incident.created_at), Incident.type, func.count()), Incident,
                     date_from, date_to).group_by(func.date(Incident.created_at), Incident.type).all()
    days = {}
    for day, kind, n in per_day:
        days.setdefault(str(day), {"day": str(day)})[kind] = n
    return {
        "modes": modes,
        "incidents_by_type": grouped(Incident, Incident.type),
        "incidents_by_day": sorted(days.values(), key=lambda d: d["day"]),
        "vehicles_by_type": grouped(VehicleRecord, VehicleRecord.vehicle_type),
        "emergencies_by_type": grouped(EmergencyEvent, EmergencyEvent.vehicle_type),
        "emergencies": em[0], "avg_clearance": round(em[1] or 0, 1),
        "videos": _range(db.query(Video), Video, date_from, date_to).count(),
        "videos_done": _range(db.query(Video).filter(Video.status == "done"), Video, date_from, date_to).count(),
        "vehicles_captured": vq.count(),
        "plates_read": vq.filter(VehicleRecord.plate_text != "").count(),
    }


@router.get("/analytics/summary")
def analytics_summary(date_from: str = "", date_to: str = "", db: Session = Depends(get_db)):
    data = summary(db, date_from, date_to)
    data["live"] = manager.frame.get("totals") if manager.running else None
    data["sim"] = {"running": manager.running, "mode": manager.mode, "error": manager.error}
    return data


@router.get("/analytics/timeseries")
def timeseries(limit: int = 180, current_run: bool = True, db: Session = Depends(get_db)):
    query = db.query(SimSnapshot)
    if current_run:
        query = query.filter(SimSnapshot.run_id == manager.run_id)
    rows = query.order_by(SimSnapshot.id.desc()).limit(max(1, min(limit, 2000))).all()
    return [_snapshot(r, None) for r in reversed(rows)]
