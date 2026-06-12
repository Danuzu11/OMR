"""Almacén en memoria de jobs OMR (estado por job_id)."""
import time
import uuid
from pathlib import Path
from typing import Dict, Optional


class JobStore:
    """Jobs volátiles: se pierden al reiniciar la API (aceptable en dev/MVP)."""

    def __init__(self) -> None:
        self._jobs: Dict[str, Dict] = {}

    def create_job(self, file_path: Path) -> str:
        job_id = str(uuid.uuid4())
        self._jobs[job_id] = {
            "status": "pending",
            "file_path": str(file_path),
            "created_at": time.time(),
        }
        return job_id

    def get_job(self, job_id: str) -> Optional[Dict]:
        return self._jobs.get(job_id)

    def update_job(self, job_id: str, **kwargs) -> None:
        if job_id in self._jobs:
            self._jobs[job_id].update(kwargs)
