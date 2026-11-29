"""
Compatibilidad con clientes que sondean rutas estilo OpenAI (`/v1/models`).

No hay inferencia aquí: el servicio solo expone su identidad para que los
monitores/proxies que prueban endpoints de LLM reciban 200 en vez de 404.
Todo lo que viva bajo /v1 responde 200; las rutas reales (/api/omr/*) conservan
su semántica (404 si el job no existe).
"""
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["compat"], prefix="/v1")

MODEL_ID = "omr-api"
CREATED_AT = int(time.time())


def _model_entry() -> dict:
    return {
        "id": MODEL_ID,
        "object": "model",
        "created": CREATED_AT,
        "owned_by": "solfeus",
    }


@router.get("/models")
async def list_models():
    """Listado compatible con `GET /v1/models` (formato OpenAI)."""
    return {
        "object": "list",
        "data": [_model_entry()],
    }


@router.get("/models/{model_id}")
async def get_model(model_id: str):
    """Detalle de modelo; cualquier id conocido responde el servicio OMR."""
    return _model_entry()


@router.api_route("/{path:path}", methods=["GET", "POST"])
async def v1_fallback(path: str, request: Request):
    """Cualquier otra ruta /v1/* responde 200: el servicio está sano."""
    return JSONResponse(
        status_code=200,
        content={
            "status": "ok",
            "service": "omr-api",
            "note": "Endpoints OMR reales en /api/omr/*; /health para estado.",
            "path": "/v1/%s" % path,
            "method": request.method,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    )
