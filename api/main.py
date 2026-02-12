"""
API FastAPI para procesamiento OMR
"""
import os
import sys
import shutil
import logging
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, File, UploadFile, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

# MEJORA: logging básico (sin DB) para depuración y auditoría
logging.basicConfig(
    level=logging.INFO,
    filename="omr.log",
    filemode="a",
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("omr.api")

# Asegurar que el directorio raíz esté en el path para imports
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from api.models import OMRRequest, OMRResponse, OMRResult, ProcessingStatus
from api.omr_processor import OMRProcessor

# Inicializar FastAPI
app = FastAPI(
    title="OMR Processing API",
    description="API para procesamiento de partituras usando OEMER",
    version="1.0.0"
)

# CORS para permitir requests desde frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # En producción, especifica los orígenes permitidos
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Inicializar procesador
processor = OMRProcessor(
    uploads_dir="uploads",
    results_dir="results"
)


def process_omr_background(
    job_id: str,
    file_path: Path,
    use_tf: bool,
    save_cache: bool,
    deskew: bool
):
    """Función para procesar OMR en background"""
    # MEJORA: log inicio del job
    log.info("Job %s iniciado: file=%s deskew=%s", job_id, file_path, deskew)
    processor.update_job(job_id, status="processing")

    result = processor.process_image(
        file_path=file_path,
        job_id=job_id,
        use_tensorflow=use_tf,
        save_cache=save_cache,
        deskew=deskew
    )

    elapsed = result.get("processing_time")
    if result["success"]:
        log.info("Job %s completado en %.2fs, musicxml=%s", job_id, elapsed, result.get("musicxml_path"))
        processor.update_job(
            job_id,
            status="completed",
            musicxml_path=result.get("musicxml_path"),
            visualization_path=result.get("visualization_path"),
            processing_time=elapsed
        )
    else:
        log.warning("Job %s falló en %.2fs: %s", job_id, elapsed, result.get("error"))
        processor.update_job(
            job_id,
            status="failed",
            error=result.get("error"),
            processing_time=elapsed
        )


@app.get("/")
async def root():
    """Endpoint raíz"""
    return {
        "message": "OMR Processing API",
        "version": "1.0.0",
        "endpoints": {
            "process": "POST /api/omr/process",
            "completed": "GET /api/omr/completed",
            "status": "GET /api/omr/status/{job_id}",
            "result": "GET /api/omr/result/{job_id}",
            "download": "GET /api/omr/download/{job_id}/{file_type}"
        }
    }


@app.post("/api/omr/process", response_model=OMRResponse)
async def process_omr(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    use_tensorflow: bool = False,
    save_cache: bool = False,
    deskew: bool = True
):
    """
    Endpoint para procesar una partitura
    
    Args:
        file: Archivo PDF o imagen de partitura
        use_tensorflow: Usar TensorFlow en lugar de Onnxruntime
        save_cache: Guardar cache del modelo
        deskew: Habilitar corrección de inclinación
    """
    # Validar tipo de archivo
    allowed_extensions = {'.pdf', '.png', '.jpg', '.jpeg', '.tiff', '.tif'}
    file_ext = Path(file.filename).suffix.lower()
    
    if file_ext not in allowed_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Formato no soportado. Formatos permitidos: {', '.join(allowed_extensions)}"
        )
    
    # Guardar archivo subido
    uploads_dir = Path("uploads")
    uploads_dir.mkdir(exist_ok=True)
    
    # Sanitizar nombre de archivo para evitar problemas con caracteres especiales
    safe_filename = "".join(c for c in file.filename if c.isalnum() or c in "._- ")
    if not safe_filename:
        safe_filename = "uploaded_file"
        # Agregar extensión si existe
        if file_ext:
            safe_filename += file_ext
    
    file_path = uploads_dir / safe_filename
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    # Crear job
    job_id = processor.create_job(file_path)
    
    # Procesar en background
    background_tasks.add_task(
        process_omr_background,
        job_id=job_id,
        file_path=file_path,
        use_tf=use_tensorflow,
        save_cache=save_cache,
        deskew=deskew
    )
    
    return OMRResponse(
        success=True,
        job_id=job_id,
        message="Procesamiento iniciado. Usa /api/omr/status/{job_id} para ver el estado.",
        status=ProcessingStatus.PENDING
    )


# MEJORA: endpoint para listar jobs completados (evita 404 en frontend Reproducir Música)
@app.get("/api/omr/completed")
async def get_completed_jobs():
    """Devuelve la lista de jobs completados con job_id y nombre para el reproductor."""
    completed = []
    for jid, job in processor.jobs.items():
        if job.get("status") != "completed":
            continue
        fp = job.get("file_path")
        name = Path(fp).stem if fp else jid
        completed.append({
            "job_id": jid,
            "name": name,
            "musicxml_path": job.get("musicxml_path"),
            "visualization_path": job.get("visualization_path"),
        })
    return completed


@app.get("/api/omr/status/{job_id}", response_model=OMRResult)
async def get_status(job_id: str):
    """Obtiene el estado de un job de procesamiento"""
    job = processor.get_job_status(job_id)
    
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    
    return OMRResult(
        job_id=job_id,
        status=ProcessingStatus(job["status"]),
        musicxml_path=job.get("musicxml_path"),
        visualization_path=job.get("visualization_path"),
        error=job.get("error"),
        processing_time=job.get("processing_time")
    )


@app.get("/api/omr/result/{job_id}")
async def get_result(job_id: str):
    """Obtiene el resultado completo de un job"""
    job = processor.get_job_status(job_id)
    
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    
    if job["status"] != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"El job aún no está completado. Estado: {job['status']}"
        )
    
    result = {
        "job_id": job_id,
        "status": job["status"],
        "musicxml_path": job.get("musicxml_path"),
        "visualization_path": job.get("visualization_path"),
        "processing_time": job.get("processing_time")
    }
    
    # Leer contenido del MusicXML si existe
    if job.get("musicxml_path"):
        musicxml_path = Path(job["musicxml_path"])
        if musicxml_path.exists():
            with open(musicxml_path, "r", encoding="utf-8") as f:
                result["musicxml_content"] = f.read()
    
    return result


@app.get("/api/omr/download/{job_id}/{file_type}")
async def download_file(job_id: str, file_type: str):
    """
    Descarga un archivo del resultado
    
    Args:
        job_id: ID del job
        file_type: Tipo de archivo ('musicxml' o 'visualization')
    """
    job = processor.get_job_status(job_id)
    
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    
    if job["status"] != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"El job aún no está completado. Estado: {job['status']}"
        )
    
    file_path = None
    media_type = None
    
    if file_type == "musicxml":
        file_path = job.get("musicxml_path")
        media_type = "application/xml"
    elif file_type == "visualization":
        file_path = job.get("visualization_path")
        media_type = "image/png"
    else:
        raise HTTPException(
            status_code=400,
            detail="Tipo de archivo no válido. Usa 'musicxml' o 'visualization'"
        )
    
    if not file_path:
        raise HTTPException(status_code=404, detail="Archivo no encontrado en el resultado del job")
    
    file_path_obj = Path(file_path)
    if not file_path_obj.exists():
        raise HTTPException(
            status_code=404, 
            detail=f"Archivo no encontrado en la ruta: {file_path}"
        )
    
    return FileResponse(
        path=str(file_path_obj.resolve()),
        media_type=media_type,
        filename=file_path_obj.name
    )


if __name__ == "__main__":
    import sys
    import os
    # Asegurar que el directorio raíz esté en el path
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )

