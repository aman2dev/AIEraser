"""In-memory job tracking with a background worker thread.

Deliberately simple: good for a single-process MVP and small hosts. Swap for
Redis + RQ/Celery if you need multiple workers or survive restarts.
"""

from __future__ import annotations

import threading
import time
import uuid
from pathlib import Path


class Job:
    def __init__(self, job_id: str, meta: dict):
        self.id = job_id
        self.meta = meta
        self.status = "queued"  # queued | running | done | error
        self.progress = 0.0
        self.message = "Queued"
        self.error: str | None = None
        self.created_at = time.time()
        self.finished_at: float | None = None
        self.output_name: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "status": self.status,
            "progress": round(self.progress, 4),
            "message": self.message,
            "error": self.error,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "meta": self.meta,
            "output_name": self.output_name,
        }


class JobManager:
    def __init__(self, base_dir: str | Path):
        self.base = Path(base_dir)
        self.base.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def create(self, meta: dict) -> Job:
        job_id = uuid.uuid4().hex[:12]
        job = Job(job_id, meta)
        (self.base / job_id).mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def dir(self, job_id: str) -> Path:
        return self.base / job_id

    def run_async(self, job: Job, target, *args) -> threading.Thread:
        def wrapper():
            job.status = "running"
            job.message = "Processing"
            try:
                target(job, *args)
                job.status = "done"
                job.progress = 1.0
                job.message = "Done"
            except Exception as exc:  # surface any engine error to the client
                job.status = "error"
                job.error = str(exc)
                job.message = "Failed"
            finally:
                job.finished_at = time.time()

        thread = threading.Thread(target=wrapper, daemon=True)
        thread.start()
        return thread
