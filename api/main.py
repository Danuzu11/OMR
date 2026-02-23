"""
API FastAPI para procesamiento OMR
"""
import os
import sys
import shutil
from pathlib import Path
from fastapi import FastAPI, File, UploadFile, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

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

# Inicializar procesador (salida en salida_omr/)
processor = OMRProcessor(
    uploads_dir="uploads",
    results_dir="salida_omr"
)


def run_oemer_background(job_id: str):
    """Ejecuta OEMER sobre la imagen preprocesada del job (en background)."""
    print("[OMR] run_oemer iniciado para job", job_id)
    result = processor.run_oemer(job_id)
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
        print("[OMR] Job", job_id, "OEMER falló:", result.get("error"), file=sys.stderr)
        processor.update_job(
            job_id,
            status="failed",
            error=result.get("error"),
            processing_time=elapsed,
        )


@app.get("/")
async def root():
    """Endpoint raíz"""
    return {
        "message": "OMR Processing API",
        "version": "1.0.0",
        "endpoints": {
            "process": "POST /api/omr/process (guarda imagen preprocesada)",
            "run_oemer": "POST /api/omr/run-oemer/{job_id} (pasar imagen a OEMER)",
            "preprocessed_image": "GET /api/omr/preprocessed-image/{job_id}",
            "completed": "GET /api/omr/completed",
            "status": "GET /api/omr/status/{job_id}",
            "result": "GET /api/omr/result/{job_id}",
            "download": "GET /api/omr/download/{job_id}/{file_type}"
        }
    }


@app.post("/api/omr/process", response_model=OMRResponse)
async def process_omr(file: UploadFile = File(...)):
    """
    Sube PDF o imagen y guarda la imagen preprocesada en imagen_preprocesada/<nombre>_<job_id>/.
    No ejecuta OEMER. Para eso llama POST /api/omr/run-oemer/{job_id} cuando quieras.
    """
    allowed_extensions = {".pdf", ".png", ".jpg", ".jpeg", ".tiff", ".tif"}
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
        message="Imagen preprocesada lista. Revisa la imagen y luego POST /api/omr/run-oemer/%s para pasar a OEMER." % job_id,
        status=ProcessingStatus.IMAGE_READY,
    )


@app.post("/api/omr/run-oemer/{job_id}", response_model=OMRResponse)
async def run_oemer(job_id: str, background_tasks: BackgroundTasks):
    """Ejecuta OEMER sobre la imagen preprocesada del job. El job debe estar en estado image_ready."""
    job = processor.get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    if job.get("status") != "image_ready":
        raise HTTPException(
            status_code=400,
            detail='Job no tiene imagen lista. Estado actual: %s. Sube primero con POST /api/omr/process.' % job.get("status"),
        )
    background_tasks.add_task(run_oemer_background, job_id)
    return OMRResponse(
        success=True,
        job_id=job_id,
        message="OEMER iniciado. Usa GET /api/omr/status/%s para ver el estado." % job_id,
        status=ProcessingStatus.PROCESSING,
    )


@app.get("/api/omr/preprocessed-image/{job_id}")
async def get_preprocessed_image(job_id: str):
    """Devuelve la imagen preprocesada del job (para verificar antes de pasar a OEMER)."""
    job = processor.get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    path = job.get("preprocessed_image_path")
    if not path:
        raise HTTPException(status_code=404, detail="No hay imagen preprocesada para este job")
    path_obj = Path(path)
    if not path_obj.exists():
        raise HTTPException(status_code=404, detail="Archivo de imagen no encontrado")
    return FileResponse(
        path=str(path_obj.resolve()),
        media_type="image/png",
        filename=path_obj.name,
    )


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
        preprocessed_image_path=job.get("preprocessed_image_path"),
        preprocessed_folder=job.get("preprocessed_folder"),
        error=job.get("error"),
        processing_time=job.get("processing_time"),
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

