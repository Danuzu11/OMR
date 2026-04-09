"""
API FastAPI para procesamiento OMR.
Uso exclusivo de CPU (no GPU); se fuerza en start_api antes de cargar este módulo.

--- Endpoints usados por el FRONT (SolfeusAIStudio + Trigger.dev) ---
  POST /api/omr/process          Subir solo PDF → job_id, imagen preprocesada (1ª página raster)
  POST /api/omr/run-oemer/{id}   Lanzar OEMER en background
  GET  /api/omr/status/{id}      Estado del job (pending | image_ready | processing | completed | failed)
  GET  /api/omr/download/{id}/musicxml
  GET  /api/omr/download/{id}/visualization

--- Endpoints usados por STREAMLIT (pruebas OMR en frontend_test/app.py) ---
  Los mismos anteriores, más:
  GET  /api/omr/preprocessed-image/{id}   Ver imagen antes de pasar a OEMER
  GET  /api/omr/completed                  Lista de jobs completados
  GET  /api/omr/result/{id}                Resultado completo (incl. musicxml_content)
  GET  /player?job_id=xxx                  Página HTML reproductor MusicXML

--- Comparar OEMER puro vs music21 (api/music_functions.py) ---
  Los XML se guardan en salida_omr/raw/ y salida_omr/corrected/ al completar el job.
  GET  /api/omr/compare/raw/{id}           Descargar MusicXML OEMER puro
  GET  /api/omr/compare/corrected/{id}     Descargar MusicXML corregido por music21
  GET  /api/omr/play/{id}/midi?version=raw|corrected   Reproducir como MIDI (music21)
"""
import os
import sys

# Refuerzo: CPU solo por si se levanta la API sin start_api.py
if "CUDA_VISIBLE_DEVICES" not in os.environ:
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
if "ORT_USE_CUDA" not in os.environ:
    os.environ["ORT_USE_CUDA"] = "0"

import shutil
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, File, UploadFile, HTTPException, BackgroundTasks, Body
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

# Asegurar que el directorio raíz esté en el path para imports
project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from api.models import OMRRequest, OMRResponse, OMRResult, ProcessingStatus, RunOemerRequest
from api.omr_processor import OMRProcessor
from api import music_functions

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


def run_oemer_background(job_id: str, without_deskew: bool = False):
    """Ejecuta OEMER sobre la imagen preprocesada del job (en background)."""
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
        try:
            music_functions.copy_job_to_raw_and_corrected_folders(processor.results_dir, job_id)
        except Exception as e:
            print("[OMR] No se pudo copiar a carpetas raw/corrected:", e, file=sys.stderr)
    else:
        error_msg = result.get("error") or "OEMER falló sin mensaje"
        print("[OMR] Job", job_id, "OEMER falló:", error_msg, file=sys.stderr)
        processor.update_job(
            job_id,
            status="failed",
            error=error_msg,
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
            "download": "GET /api/omr/download/{job_id}/{file_type}",
            "compare_raw": "GET /api/omr/compare/raw/{job_id} (MusicXML OEMER puro)",
            "compare_corrected": "GET /api/omr/compare/corrected/{job_id} (MusicXML music21)",
            "play_midi": "GET /api/omr/play/{job_id}/midi?version=raw|corrected",
            "player": "GET /player?job_id={job_id} (reproductor MusicXML)"
        }
    }


@app.get("/player", response_class=HTMLResponse)
async def player_page():
    """Reproductor simple de MusicXML. Usar: /player?job_id=xxx"""
    player_path = project_root / "static" / "player.html"
    if not player_path.exists():
        raise HTTPException(status_code=404, detail="player.html no encontrado")
    return FileResponse(path=str(player_path.resolve()), media_type="text/html")


@app.post("/api/omr/process", response_model=OMRResponse)
async def process_omr(file: UploadFile = File(...)):
    """
    Sube solo PDF y guarda la imagen preprocesada (primera página como PNG) en imagen_preprocesada/<nombre>_<job_id>/.
    No ejecuta OEMER. Para eso llama POST /api/omr/run-oemer/{job_id} cuando quieras.
    """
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
        message="Imagen preprocesada lista. Revisa la imagen y luego POST /api/omr/run-oemer/%s para pasar a OEMER." % job_id,
        status=ProcessingStatus.IMAGE_READY,
    )


@app.post("/api/omr/run-oemer/{job_id}", response_model=OMRResponse)
async def run_oemer(
    job_id: str,
    background_tasks: BackgroundTasks,
    body: Optional[RunOemerRequest] = Body(None),
):
    """Ejecuta OEMER sobre la imagen preprocesada del job. body.without_deskew=True fuerza --without-deskew (PDFs limpios)."""
    if body is None:
        body = RunOemerRequest()
    job = processor.get_job_status(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job no encontrado")
    if job.get("status") != "image_ready":
        raise HTTPException(
            status_code=400,
            detail='Job no tiene imagen lista. Estado actual: %s. Sube primero con POST /api/omr/process.' % job.get("status"),
        )
    background_tasks.add_task(run_oemer_background, job_id, body.without_deskew)
    return OMRResponse(
        success=True,
        job_id=job_id,
        message="OEMER iniciado. Usa GET /api/omr/status/%s para ver el estado." % job_id,
        status=ProcessingStatus.PROCESSING,
    )


@app.get("/api/omr/preprocessed-image/{job_id}")
async def get_preprocessed_image(job_id: str):
    """Devuelve la imagen preprocesada del job. Busca en memoria o en imagen_preprocesada/ (carpetas *_job_id)."""
    path_obj = None
    job = processor.get_job_status(job_id)
    if job and job.get("preprocessed_image_path"):
        path_obj = Path(job["preprocessed_image_path"])
        if not path_obj.exists():
            path_obj = None
    if path_obj is None:
        path_obj = music_functions.get_preprocessed_image_path(processor.imagen_preprocesada_dir, job_id)
    if not path_obj or not path_obj.exists():
        raise HTTPException(status_code=404, detail="No hay imagen preprocesada para este job")
    return FileResponse(
        path=str(path_obj.resolve()),
        media_type="image/png",
        filename=path_obj.name,
    )


@app.get("/api/omr/completed")
async def get_completed_jobs():
    """Devuelve la lista de jobs completados (en memoria) con job_id y nombre."""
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


@app.get("/api/omr/list-from-folders")
async def list_from_folders():
    """Lista partituras que ya existen en salida_omr/raw/ y corrected/ (desde disco). No depende de memoria."""
    items = music_functions.list_available_jobs_from_folders(processor.results_dir)
    return items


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


# --- Comparar OEMER puro vs music21 (music_functions; no toca omr_processor) ---

@app.get("/api/omr/compare/raw/{job_id}")
async def download_raw_musicxml(job_id: str):
    """Descarga el MusicXML tal como lo devuelve OEMER. Sirve desde disco (raw/) aunque el job no esté en memoria."""
    path = music_functions.get_raw_xml_path(processor.results_dir, job_id)
    if not path or not path.exists():
        job = processor.get_job_status(job_id)
        if not job or job.get("status") != "completed":
            raise HTTPException(status_code=404, detail="No se encontró MusicXML crudo (OEMER) para este job")
        path = music_functions.get_raw_xml_path(processor.results_dir, job_id)
        if not path or not path.exists():
            raise HTTPException(status_code=404, detail="No se encontró MusicXML crudo para este job")
    return FileResponse(
        path=str(path.resolve()),
        media_type="application/xml",
        filename="%s_raw.musicxml" % job_id,
    )


@app.get("/api/omr/compare/corrected/{job_id}")
async def download_corrected_musicxml(job_id: str):
    """Descarga el MusicXML corregido por music21. Sirve desde disco (corrected/) aunque el job no esté en memoria."""
    path = music_functions.get_corrected_xml_path(processor.results_dir, job_id)
    if not path or not path.exists():
        job = processor.get_job_status(job_id)
        if not job or job.get("status") != "completed":
            raise HTTPException(status_code=404, detail="No se encontró MusicXML corregido (music21) para este job")
        path = music_functions.get_corrected_xml_path(processor.results_dir, job_id)
        if not path or not path.exists():
            raise HTTPException(status_code=404, detail="No se encontró MusicXML corregido para este job")
    return FileResponse(
        path=str(path.resolve()),
        media_type="application/xml",
        filename="%s_corrected.musicxml" % job_id,
    )


@app.get("/api/omr/play/{job_id}/midi")
async def play_job_as_midi(job_id: str, version: str = "corrected"):
    """
    Convierte el MusicXML del job a MIDI con music21. Sirve desde disco (raw/ o corrected/) aunque el job no esté en memoria.
    version: 'raw' = OEMER puro, 'corrected' = music21 (por defecto).
    """
    if version == "raw":
        path = music_functions.get_raw_xml_path(processor.results_dir, job_id)
    else:
        path = music_functions.get_corrected_xml_path(processor.results_dir, job_id)
    if not path or not path.exists():
        raise HTTPException(status_code=404, detail="No se encontró MusicXML para este job (version=%s)" % version)
    midi_bytes, midi_error = music_functions.musicxml_to_midi_bytes(path)
    if not midi_bytes:
        raise HTTPException(
            status_code=500,
            detail=midi_error or "No se pudo convertir MusicXML a MIDI (revisa music21)",
        )
    return Response(
        content=midi_bytes,
        media_type="audio/midi",
        headers={"Content-Disposition": "inline; filename=%s_%s.mid" % (job_id, version)},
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

