import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..config import EVIDENCE_DIR, UPLOAD_DIR
from ..db import Video, get_db
from ..video import detectors, pipeline

router = APIRouter(prefix="/api/videos", tags=["video analysis"])
ALLOWED = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v", ".mpg", ".mpeg", ".wmv"}


def as_dict(v: Video):
    return {"id": v.id, "created_at": v.created_at.isoformat() + "Z", "name": v.original_name,
            "location": v.location, "status": v.status, "progress": v.progress, "duration": v.duration,
            "fps": v.fps, "width": v.width, "height": v.height, "summary": v.summary or {},
            "error": v.error, "url": f"/media/uploads/{v.stored_name}"}


@router.get("/capabilities")
def capabilities():
    return detectors.capabilities()


@router.get("")
def list_videos(db: Session = Depends(get_db)):
    return [as_dict(v) for v in db.query(Video).order_by(Video.id.desc()).all()]


@router.get("/{video_id}")
def get_video(video_id: int, db: Session = Depends(get_db)):
    v = db.get(Video, video_id)
    if not v:
        raise HTTPException(404, "Video not found")
    return as_dict(v)


@router.post("")
def upload(file: UploadFile = File(...), location: str = Form(""), db: Session = Depends(get_db)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(400, f"Unsupported file type '{ext}'. Use one of: {', '.join(sorted(ALLOWED))}")
    stored = f"{uuid.uuid4().hex}{ext}"
    with open(UPLOAD_DIR / stored, "wb") as out:
        shutil.copyfileobj(file.file, out)
    v = Video(original_name=file.filename, stored_name=stored, location=location[:255], status="queued")
    db.add(v)
    db.commit()
    pipeline.enqueue(v.id)
    return as_dict(v)


@router.post("/{video_id}/reanalyze")
def reanalyze(video_id: int, db: Session = Depends(get_db)):
    v = db.get(Video, video_id)
    if not v:
        raise HTTPException(404, "Video not found")
    if v.status in ("queued", "processing"):
        raise HTTPException(409, "This video is already being analysed.")
    v.status, v.progress = "queued", 0
    db.commit()
    pipeline.enqueue(v.id)
    return as_dict(v)


@router.delete("/{video_id}")
def delete(video_id: int, db: Session = Depends(get_db)):
    v = db.get(Video, video_id)
    if not v:
        raise HTTPException(404, "Video not found")
    if v.status == "processing":
        raise HTTPException(409, "Wait for the analysis to finish before deleting this video.")
    pipeline.clear_results(db, video_id)
    shutil.rmtree(EVIDENCE_DIR / str(video_id), ignore_errors=True)
    (UPLOAD_DIR / v.stored_name).unlink(missing_ok=True)
    db.delete(v)
    db.commit()
    return {"ok": True}
