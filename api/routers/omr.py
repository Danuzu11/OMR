"""
Rutas HTTP OMR — contrato estable con SolfeusTrigger.dev.

NO renombrar paths ni cambiar formas de respuesta sin actualizar el worker.
"""
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Optional
import urllib.request
import json

from fastapi import APIRouter, BackgroundTasks, Body, File, HTTPException, Form, UploadFile
from fastapi.responses import FileResponse

from api.models import OMRResponse, OMRResult, ProcessingStatus, RunOemerRequest
from api.services.omr_processor import OMRProcessor

router = APIRouter(tags=["omr"])

# Instancia compartida (misma que antes en main.py)
processor = OMRProcessor(
    uploads_dir="uploads",
    results_dir="salida_omr",
)


def run_oemer_background(job_id: str, without_deskew: bool = False) -> None:
    """Tarea background: OEMER + actualización de job a completed/failed."""
    print("[OMR] run_oemer iniciado para job", job_id, "without_deskew=%s" % without_deskew)
    result = processor.run_oemer(job_id, without_deskew_override=without_deskew)
    elapsed = result.get("processing_time", 0)
    if result.get("success"):
        print("[OMR] Job", job_id, "OEMER completado en %.2fs" % elapsed)
        processor.update_job(
            job_id,
            status="completed",
            musicxml_path=result.get("musicxml_path"),
            visualization_path=result.get("visualization_path"),
            processing_time=elapsed,
        )
    else:
        error_msg = result.get("error") or "OEMER falló sin mensaje"
        print("[OMR] Job", job_id, "OEMER falló:", error_msg, file=sys.stderr)
        processor.update_job(
            job_id,
            status="failed",
            error=error_msg,
            processing_time=elapsed,
        )


def run_oemer_with_callback(
    job_id: str,
    callback_url: str,
    job_ref: str,
    without_deskew: bool = False,
) -> None:
    """Tarea background: OEMER + callback a SolfeusAI cuando termina."""
    print("[OMR] callback job", job_id, "→", callback_url)
    result = processor.run_oemer(job_id, without_deskew_override=without_deskew)
    elapsed = result.get("processing_time", 0)
    api_url = "http://%s:%s" % (
        os.environ.get("OMR_HOST", "0.0.0.0"),
        os.environ.get("OMR_PORT", "8000"),
    )

    if result.get("success"):
        print("[OMR] Job", job_id, "completado en %.2fs, llamando callback" % elapsed)
        processor.update_job(
            job_id,
            status="completed",
            musicxml_path=result.get("musicxml_path"),
            visualization_path=result.get("visualization_path"),
            processing_time=elapsed,
        )
        payload = {
            "job_ref": job_ref,
            "status": "completed",
            "omr_job_id": job_id,
            "musicxml_url": "%s/api/omr/download/%s/musicxml" % (api_url, job_id),
            "visualization_url": "%s/api/omr/download/%s/visualization" % (api_url, job_id),
            "processing_time": elapsed,
            "error": None,
        }
    else:
        error_msg = result.get("error") or "OEMER falló sin mensaje"
        print("[OMR] Job", job_id, "falló:", error_msg, file=sys.stderr)
        processor.update_job(
            job_id,
            status="failed",
            error=error_msg,
            processing_time=elapsed,
        )
        payload = {
            "job_ref": job_ref,
            "status": "failed",
            "omr_job_id": job_id,
            "musicxml_url": None,
            "visualization_url": None,
            "processing_time": elapsed,
            "error": error_msg,
        }

    try:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            callback_url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            print("[OMR] Callback", resp.status, "para job", job_id)
    except Exception as cb_err:
        print("[OMR] Callback falló para job", job_id, ":", cb_err, file=sys.stderr)


@router.post("/api/omr/process", response_model=OMRResponse)
async def process_omr(file: UploadFile = File(...)):
    """Recibe PDF, crea job y deja imagen lista (sin ejecutar OEMER)."""
    allowed_extensions = {".pdf"}
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail="Formato no soportado. Permitidos: %s" % ", ".join(allowed_extensions),
        )
    uploads_dir = Path("uploads")
    uploads_dir.mkdir(exist_ok=True)
    safe_filename = "".join(c for c in file.filename if c.isalnum() or c in "._- ") or "uploaded_file"
    if file_ext:
        safe_filename += file_ext
    file_path = uploads_dir / safe_filename
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    job_id = processor.create_job(file_path)
    result = processor.save_preprocessed_image(file_path, job_id)
    if not result.get("success"):
        processor.update_job(job_id, status="failed", error=result.get("error"))
        raise HTTPException(status_code=400, detail=result.get("error", "Error al guardar imagen"))
    processor.update_job(
        job_id,
        status="image_ready",
        preprocessed_image_path=result.get("preprocessed_image_path"),
        preprocessed_folder=result.get("preprocessed_folder"),
    )
    return OMRResponse(
        success=True,
        job_id=job_id,
        message="Imagen preprocesada lista. POST /api/omr/run-oemer/%s para OEMER." % job_id,
        status=ProcessingStatus.IMAGE_READY,
    )


@router.post("/api/omr/process-and-run")
async def process_and_run(file: UploadFile = File(...)):
    """Pipeline completo sync: PDF -> imagen -> OEMER -> MusicXML. Espera hasta que termine."""
    allowed_extensions = {".pdf"}
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail="Formato no soportado. Permitidos: %s" % ", ".join(allowed_extensions),
        )

    uploads_dir = Path("uploads")
    uploads_dir.mkdir(exist_ok=True)
    safe_filename = "".join(c for c in file.filename if c.isalnum() or c in "._- ") or "uploaded_file"
    if file_ext:
        safe_filename += file_ext
    file_path = uploads_dir / safe_filename
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    job_id = processor.create_job(file_path)
    result = processor.process_and_run_sync(file_path, job_id)

    if result.get("success"):
        return {
            "success": True,
            "job_id": job_id,
            "status": "completed",
            "musicxml_path": result.get("musicxml_path"),
            "visualization_path": result.get("visualization_path"),
            "processing_time": result.get("processing_time"),
        }
    else:
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Error en pipeline OMR"),
        )


@router.post("/api/omr/process-and-callback")
async def process_and_callback(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    callback_url: str = Form(...),
    job_ref: str = Form(""),
    without_deskew: bool = Form(True),
):
    """Recibe PDF, procesa, y avisa a SolfeusAI cuando termina (sin poll)."""
    allowed_extensions = {".pdf"}
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail="Formato no soportado. Permitidos: %s" % ", ".join(allowed_extensions),
        )

    uploads_dir = Path("uploads")
    uploads_dir.mkdir(exist_ok=True)
    safe_filename = "".join(c for c in file.filename if c.isalnum() or c in "._- ") or "uploaded_file"
    if file_ext:
        safe_filename += file_ext
    file_path = uploads_dir / safe_filename
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    job_id = processor.create_job(file_path)

    # Preprocesar imagen (síncrono, rápido)
    preprocess_result = processor.save_preprocessed_image(file_path, job_id)
    if not preprocess_result.get("success"):
        processor.update_job(job_id, status="failed", error=preprocess_result.get("error"))
        raise HTTPException(status_code=400, detail=preprocess_result.get("error"))
    processor.update_job(
        job_id,
        status="image_ready",
        preprocessed_image_path=preprocess_result.get("preprocessed_image_path"),
        preprocessed_folder=preprocess_result.get("preprocessed_folder"),
    )

    # OEMER en background + callback cuando termine
    background_tasks.add_task(
        run_oemer_with_callback, job_id, callback_url, job_ref, without_deskew
    )

    return {
        "success": True,
        "job_id": job_id,
        "job_ref": job_ref,
        "status": "processing",
    }


@router.post("/api/omr/run-oemer/{job_id}", response_model=OMRResponse)
async def run_oemer(
    job_id: str,
    background_tasks: BackgroundTasks,
    body: Optional[RunOemerRequest] = Body(None),
):
    """Agenda OEMER en background; respuesta HTTP inmediata."""
    if body is None:
        body = RunOemerRequest()
    job = processor.get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    if job.get("status") != "image_ready":
        raise HTTPException(
            status_code=400,
            detail="Job no tiene imagen lista. Estado actual: %s. Sube primero con POST /api/omr/process."
            % job.get("status"),
        )
    background_tasks.add_task(run_oemer_background, job_id, body.without_deskew)
    return OMRResponse(
        success=True,
        job_id=job_id,
        message="OEMER iniciado. GET /api/omr/status/%s para el estado." % job_id,
        status=ProcessingStatus.PROCESSING,
    )


@router.get("/api/omr/status/{job_id}", response_model=OMRResult)
async def get_status(job_id: str):
    """Estado del job para polling (Trigger espera completed | failed)."""
    job = processor.get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    return OMRResult(
        job_id=job_id,
        status=ProcessingStatus(job["status"]),
        musicxml_path=job.get("musicxml_path"),
        visualization_path=job.get("visualization_path"),
        preprocessed_image_path=job.get("preprocessed_image_path"),
        preprocessed_folder=job.get("preprocessed_folder"),
        error=job.get("error"),
        processing_time=job.get("processing_time"),
    )


@router.get("/api/omr/download/{job_id}/{file_type}")
async def download_file(job_id: str, file_type: str):
    """Sirve MusicXML o visualización tras status completed."""
    job = processor.get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    if job["status"] != "completed":
        raise HTTPException(
            status_code=400,
            detail="El job aún no está completado. Estado: %s" % job["status"],
        )
    if file_type == "musicxml":
        file_path = job.get("musicxml_path")
        media_type = "application/xml"
    elif file_type == "visualization":
        file_path = job.get("visualization_path")
        media_type = "image/png"
    else:
        raise HTTPException(
            status_code=400,
            detail="Tipo no válido. Usa 'musicxml' o 'visualization'",
        )
    if not file_path:
        raise HTTPException(status_code=404, detail="Archivo no encontrado en el resultado del job")
    file_path_obj = Path(file_path)
    if not file_path_obj.exists():
        raise HTTPException(status_code=404, detail="Archivo no encontrado: %s" % file_path)
    return FileResponse(
        path=str(file_path_obj.resolve()),
        media_type=media_type,
        filename=file_path_obj.name,
    )


def get_processor() -> OMRProcessor:
    """Acceso al procesador singleton (tests / herramientas)."""
    return processor
