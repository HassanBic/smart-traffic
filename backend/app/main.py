"""Smart Traffic - FastAPI application.

Start it with:  python run.py        (then open http://localhost:8000)
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import DATA_DIR, PROJECT_DIR, SIM_AUTOSTART
from .db import init_db
from .routers import records, sim, video
from .sim.runner import manager
from .video import pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if SIM_AUTOSTART:
        manager.start()
    pipeline.requeue_unfinished()
    yield
    manager.stop()


app = FastAPI(title="AI-Powered Adaptive Traffic Signal System", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(sim.router)
app.include_router(sim.ws_router)
app.include_router(video.router)
app.include_router(records.router)
app.mount("/media", StaticFiles(directory=str(DATA_DIR)), name="media")


@app.get("/api/health")
def health():
    return {"ok": True, "simulation": manager.running, "error": manager.error}


# Serve the built React dashboard (frontend/dist) so one command runs everything.
DIST = PROJECT_DIR / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(DIST / "assets")), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        file = (DIST / path).resolve()
        inside = DIST.resolve() in file.parents
        return FileResponse(file if inside and file.is_file() else DIST / "index.html")
