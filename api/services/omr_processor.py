"""
Facade del pipeline OMR: preprocesado + OEMER.

Usado por las rutas HTTP y por run_oemer_background en main/routers.
"""
import sys
import time
from pathlib import Path
from typing import Dict, Optional

from api.config import RESULTS_DIR, UPLOADS_DIR, IMAGEN_PREPROCESADA_DIR
from api.processing.oemer_runner import run_oemer as execute_oemer, verify_oemer_installation
from api.processing.preprocessor import ImagePreprocessor
from api.services.job_store import JobStore


class OMRProcessor:
    """Orquestador: jobs + preprocesado + ejecución OEMER."""

    def __init__(
        self,
        uploads_dir: str = UPLOADS_DIR,
        results_dir: str = RESULTS_DIR,
        imagen_preprocesada_dir: str = IMAGEN_PREPROCESADA_DIR,
    ):
        self.uploads_dir = Path(uploads_dir).resolve()
        self.results_dir = Path(results_dir).resolve()
        self.uploads_dir.mkdir(exist_ok=True)
        self.results_dir.mkdir(exist_ok=True)
        self._jobs = JobStore()
        self._preprocessor = ImagePreprocessor(
            uploads_dir=self.uploads_dir,
            imagen_preprocesada_dir=Path(imagen_preprocesada_dir).resolve(),
        )
        verify_oemer_installation()

    @property
    def jobs(self) -> Dict[str, Dict]:
        """Compatibilidad: acceso directo al dict de jobs (lectura)."""
        return self._jobs._jobs

    def create_job(self, file_path: Path) -> str:
        return self._jobs.create_job(file_path)

    def get_job_status(self, job_id: str) -> Optional[Dict]:
        return self._jobs.get_job(job_id)

    def update_job(self, job_id: str, **kwargs) -> None:
        self._jobs.update_job(job_id, **kwargs)

    def save_preprocessed_image(self, file_path: Path, job_id: str) -> Dict:
        return self._preprocessor.save_preprocessed_image(file_path, job_id)

    def run_oemer(self, job_id: str, without_deskew_override: Optional[bool] = None) -> Dict:
        job = self._jobs.get_job(job_id)
        if not job:
            return {"success": False, "error": "Job no encontrado"}
        if job.get("status") != "image_ready":
            return {
                "success": False,
                "error": "Job no tiene imagen lista. Estado: %s" % job.get("status"),
            }
        image_path = job.get("preprocessed_image_path")
        if not image_path:
            return {"success": False, "error": "No hay ruta de imagen preprocesada"}
        image_path = Path(image_path)
        if not image_path.exists():
            return {"success": False, "error": "Imagen preprocesada no existe: %s" % image_path}

        self.update_job(job_id, status="processing")
        start_time = time.time()
        job_output_dir = self.results_dir / job_id
        job_output_dir.mkdir(parents=True, exist_ok=True)
        is_pdf = Path(job.get("file_path") or "").suffix.lower() == ".pdf"
        use_without_deskew = (
            without_deskew_override if without_deskew_override is not None else is_pdf
        )

        try:
            return execute_oemer(
                image_path, job_output_dir, use_without_deskew, start_time
            )
        except Exception as e:
            err_msg = str(e).strip() or "Error inesperado en OEMER"
            print("[OMR] run_oemer excepción: %s" % err_msg, file=sys.stderr, flush=True)
            return {
                "success": False,
                "error": err_msg,
                "processing_time": time.time() - start_time,
            }
