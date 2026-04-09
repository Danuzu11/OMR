"""
Modelos Pydantic para la API OMR
"""
from pydantic import BaseModel
from typing import Optional
from enum import Enum


class ProcessingStatus(str, Enum):
    """Estados del procesamiento"""
    PENDING = "pending"
    IMAGE_READY = "image_ready"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class OMRRequest(BaseModel):
    """Modelo para solicitud de procesamiento"""
    use_tensorflow: bool = False
    save_cache: bool = False
    deskew: bool = True


class RunOemerRequest(BaseModel):
    """Opciones al ejecutar OEMER sobre imagen preprocesada."""
    without_deskew: bool = False  # True = forzar --without-deskew (recomendado para PDFs limpios)


class OMRResponse(BaseModel):
    """Respuesta de la API"""
    success: bool
    job_id: Optional[str] = None
    message: str
    status: Optional[ProcessingStatus] = None


class OMRResult(BaseModel):
    """Resultado del procesamiento OMR"""
    job_id: str
    status: ProcessingStatus
    musicxml_path: Optional[str] = None
    visualization_path: Optional[str] = None
    preprocessed_image_path: Optional[str] = None
    preprocessed_folder: Optional[str] = None
    error: Optional[str] = None
    processing_time: Optional[float] = None

