"""
Modelos Pydantic compartidos entre rutas FastAPI y documentación OpenAPI (/docs).

- ProcessingStatus: máquina de estados del job en memoria (OMRProcessor.jobs).
- RunOemerRequest: cuerpo opcional de POST run-oemer.
- OMRResponse: respuesta genérica con job_id + mensaje (process / run-oemer).
- OMRResult: snapshot de un job para GET status (rutas en disco + error + tiempo).
"""
from pydantic import BaseModel
from typing import Optional
from enum import Enum


class ProcessingStatus(str, Enum):
    """Estados del ciclo de vida de un job OMR (strings en JSON)."""
    PENDING = "pending"
    IMAGE_READY = "image_ready"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class RunOemerRequest(BaseModel):
    """Opciones al lanzar OEMER; el cliente puede omitir el body (defaults)."""
    without_deskew: bool = False  # True ≈ flag --without-deskew de OEMER (PDFs limpios)


class OMRResponse(BaseModel):
    """Respuesta estándar de acciones que crean o arrancan trabajo (process, run-oemer)."""
    success: bool
    job_id: Optional[str] = None
    message: str
    status: Optional[ProcessingStatus] = None


class OMRResult(BaseModel):
    """Estado detallado de un job para polling (Trigger) o inspección manual."""
    job_id: str
    status: ProcessingStatus
    musicxml_path: Optional[str] = None
    visualization_path: Optional[str] = None
    preprocessed_image_path: Optional[str] = None
    preprocessed_folder: Optional[str] = None
    error: Optional[str] = None
    processing_time: Optional[float] = None
