# `api/`

Servicio HTTP OMR (FastAPI) y módulos internos.

## Estructura

| Carpeta / archivo | Objetivo |
|-------------------|----------|
| `main.py` | App FastAPI, CORS, health `/` |
| `models.py` | Pydantic: `OMRResponse`, `OMRResult`, `ProcessingStatus` |
| `config.py` | Constantes (rutas, DPI, timeouts) |
| `routers/` | Rutas `/api/omr/*` (contrato Trigger) |
| `services/` | Jobs en memoria + facade `OMRProcessor` |
| `processing/` | Preprocesado, OEMER, MusicXML |
| `omr_processor.py` | Re-export; no editar lógica aquí |

## Arranque

```powershell
cd OMR
python start_api.py
# o: python -m uvicorn api.main:app --host 0.0.0.0 --port 8000
```

## Pruebas E2E

Ver `../tools/README.md` — script concurrente con polling.
