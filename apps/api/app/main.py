"""AIEraser API: upload a clip, erase the watermark, download it.

Runs as a standalone service (`uvicorn app.main:app`) behind the Next.js web app.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .engines import ENGINES
from .jobs import JobManager
from .video import ProcessingError, box_from_norm, ffprobe

API_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("DATA_DIR", API_DIR / "data"))
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "500"))

CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
    if o.strip()
]

JOBS = JobManager(DATA_DIR / "jobs")

app = FastAPI(title="AIEraser API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"ok": True, "engines": sorted(ENGINES)}


def _parse_box(raw: str, info: dict):
    """Parse a normalized "x,y,w,h" string (0..1) into a pixel box."""
    if not raw:
        return None
    try:
        parts = [float(p) for p in raw.split(",")]
    except ValueError:
        return None
    if len(parts) != 4 or not all(0.0 <= p <= 1.0 for p in parts):
        return None
    if parts[2] <= 0.002 or parts[3] <= 0.002:
        return None
    return box_from_norm(info["width"], info["height"], *parts)


@app.post("/api/upload")
async def upload(
    file: UploadFile = File(...),
    engine: str = Form("unblend"),
    corner: str = Form("bottom-right"),
    scale: float = Form(0.14),
    box: str = Form(""),
    intensity: float = Form(1.0),
):
    if engine not in ENGINES:
        raise HTTPException(status_code=400, detail=f"Unknown engine '{engine}'")
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file uploaded")

    ext = Path(file.filename).suffix.lower() or ".mp4"
    job = JOBS.create(
        {"filename": file.filename, "engine": engine, "corner": corner, "scale": scale}
    )
    job_dir = JOBS.dir(job.id)
    input_path = job_dir / f"input{ext}"

    limit = MAX_UPLOAD_MB * 1024 * 1024
    written = 0
    try:
        with open(input_path, "wb") as fh:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > limit:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File larger than {MAX_UPLOAD_MB} MB",
                    )
                fh.write(chunk)
    except HTTPException:
        input_path.unlink(missing_ok=True)
        raise

    try:
        info = ffprobe(input_path)
    except ProcessingError as exc:
        job.status = "error"
        job.error = str(exc)
        job.message = "Invalid video"
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    job.meta["video"] = info
    pixel_box = _parse_box(box, info)
    job.meta["box"] = pixel_box
    output_path = job_dir / "output.mp4"

    def work(job):
        engine_impl = ENGINES[engine]

        def on_progress(p: float):
            job.progress = p
            job.message = f"Processing {int(p * 100)}%"

        engine_impl.run(
            input_path,
            output_path,
            info,
            {
                "corner": corner,
                "scale": scale,
                "box": pixel_box,
                "intensity": max(0.2, min(2.0, intensity)),
            },
            on_progress,
        )
        job.output_name = output_path.name

    JOBS.run_async(job, work)
    return {"job_id": job.id, "video": info, "box": pixel_box}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.to_dict()


@app.get("/api/jobs/{job_id}/download")
def download(job_id: str):
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status != "done":
        raise HTTPException(status_code=409, detail="Job is not finished")

    path = JOBS.dir(job_id) / (job.output_name or "output.mp4")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Output file missing")
    return FileResponse(
        str(path),
        media_type="video/mp4",
        filename=f"aieraser-{job_id}.mp4",
    )
