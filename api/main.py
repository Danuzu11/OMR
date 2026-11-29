"""
API FastAPI OMR — entrada de aplicación (wiring + CORS).

Contrato HTTP estable con SolfeusTrigger.dev (tarea process-pdf-omr):
  POST /api/omr/process
  POST /api/omr/run-oemer/{job_id}
  GET  /api/omr/status/{job_id}
  GET  /api/omr/download/{job_id}/musicxml|visualization

Implementación de rutas: api/routers/omr.py
Lógica de pipeline: api/services/ + api/processing/
"""
import os
import sys
from pathlib import Path

if "CUDA_VISIBLE_DEVICES" not in os.environ:
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
if "ORT_USE_CUDA" not in os.environ:
    os.environ["ORT_USE_CUDA"] = "0"

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

project_root = Path(__file__).parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from api.routers.compat import router as compat_router
from api.routers.health import router as health_router
from api.routers.omr import router as omr_router

app = FastAPI(
    title="OMR Processing API",
    description="Procesamiento intermedio OEMER; sin UI. Consumo vía Trigger / integraciones.",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(compat_router)
app.include_router(omr_router)


@app.get("/")
async def root():
    """Health check y descubrimiento de endpoints."""
    return {
        "service": "omr-api",
        "version": "1.1.0",
        "docs": "/docs",
        "health": "/health",
        "models": "GET /v1/models",
        "endpoints": {
            "process": "POST /api/omr/process",
            "run_oemer": "POST /api/omr/run-oemer/{job_id}",
            "status": "GET /api/omr/status/{job_id}",
            "download": "GET /api/omr/download/{job_id}/musicxml|visualization",
        },
    }


if __name__ == "__main__":
    import uvicorn

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
