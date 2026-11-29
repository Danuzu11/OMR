# `api/routers/`

Rutas HTTP FastAPI. **No cambiar paths** sin actualizar `SolfeusTrigger.dev`.

| Ruta | Método | Uso |
|------|--------|-----|
| `/health` | GET | Estado del servicio + OEMER (200 ok / 503 degraded) |
| `/v1/models` | GET | Compatibilidad OpenAI; cualquier `/v1/*` responde 200 |
| `/api/omr/process` | POST | Sube PDF → `image_ready` |
| `/api/omr/run-oemer/{job_id}` | POST | Arranca OEMER en background |
| `/api/omr/status/{job_id}` | GET | Polling de estado |
| `/api/omr/download/{job_id}/musicxml` | GET | Descarga XML |
| `/api/omr/download/{job_id}/visualization` | GET | Descarga PNG |

Contrato consumido por la tarea Trigger `process-pdf-omr` (`OMR_API_URL`).
