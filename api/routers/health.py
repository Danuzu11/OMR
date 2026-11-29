"""
Health check del servicio OMR.

Responde si la API y el motor OEMER están listos para procesar partituras.
Los chequeos son baratos: no importan oemer ni cargan modelos en memoria.
"""
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from api.config import (
    IMAGEN_PREPROCESADA_DIR,
    RESULTS_DIR,
    UPLOADS_DIR,
    venv_oemer_candidates,
)

router = APIRouter(tags=["health"])

STARTED_AT = time.time()
SERVICE_VERSION = "1.1.0"

WORK_DIRS = (UPLOADS_DIR, RESULTS_DIR, IMAGEN_PREPROCESADA_DIR)


def _check_oemer_command() -> dict:
    """Ejecutable OEMER en PATH o en el venv actual."""
    found = shutil.which("oemer")
    if found:
        return {"ok": True, "path": found}
    for candidate in venv_oemer_candidates():
        if candidate.exists():
            return {"ok": True, "path": str(candidate)}
    return {"ok": False, "path": None, "error": "oemer no encontrado en PATH ni en el venv"}


def _check_oemer_library() -> dict:
    """Paquete oemer instalado (sin importarlo)."""
    try:
        from importlib.metadata import version

        pkg_version = version("oemer")
    except Exception:
        pkg_version = None

    try:
        from importlib.util import find_spec

        spec = find_spec("oemer")
    except Exception as exc:
        return {"ok": False, "version": pkg_version, "error": str(exc)}

    if spec is None:
        return {
            "ok": False,
            "version": pkg_version,
            "error": "paquete oemer no instalado: pip install oemer",
        }
    return {"ok": True, "version": pkg_version, "path": getattr(spec, "origin", None)}


def _check_models() -> dict:
    """Modelos sklearn de oemer (los que rompen si cambia la versión de sklearn)."""
    try:
        from importlib.util import find_spec

        spec = find_spec("oemer")
    except Exception:
        spec = None
    if spec is None or not spec.origin:
        return {"ok": False, "count": 0, "error": "oemer no instalado"}

    model_dir = Path(spec.origin).parent / "sklearn_models"
    if not model_dir.is_dir():
        return {"ok": False, "count": 0, "path": str(model_dir), "error": "carpeta de modelos ausente"}
    models = [p for p in model_dir.glob("*.model") if not p.name.endswith(".bak")]
    return {"ok": bool(models), "count": len(models), "path": str(model_dir)}


def _check_work_dirs() -> dict:
    """Directorios de trabajo existen (o se pueden crear) y son escribibles."""
    details = {}
    all_ok = True
    for name in WORK_DIRS:
        path = Path(name)
        try:
            path.mkdir(parents=True, exist_ok=True)
            writable = os.access(path, os.W_OK)
        except OSError as exc:
            details[name] = {"ok": False, "path": str(path), "error": str(exc)}
            all_ok = False
            continue
        details[name] = {"ok": writable, "path": str(path.resolve())}
        all_ok = all_ok and writable
    return {"ok": all_ok, "dirs": details}


@router.get("/health")
async def health():
    """
    Estado del servicio OMR.

    200 + status=ok  → API arriba y OEMER listo para procesar.
    503 + status=degraded → falta OEMER, modelos o directorios de trabajo.
    """
    checks = {
        "oemer_command": _check_oemer_command(),
        "oemer_library": _check_oemer_library(),
        "sklearn_models": _check_models(),
        "work_dirs": _check_work_dirs(),
    }
    ready = all(check["ok"] for check in checks.values())

    payload = {
        "status": "ok" if ready else "degraded",
        "service": "omr-api",
        "version": SERVICE_VERSION,
        "omr_ready": ready,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
    }
    return JSONResponse(status_code=200 if ready else 503, content=payload)
