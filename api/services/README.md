# `api/services/`

Orquestación y estado de jobs (sin HTTP).

| Módulo | Responsabilidad |
|--------|-----------------|
| `job_store.py` | CRUD de jobs en memoria (`pending` → `completed`) |
| `omr_processor.py` | Facade: preprocesado + OEMER + actualización de jobs |

**Contrato externo:** `OMRProcessor` se importa desde `api.omr_processor` (re-export) para no romper imports existentes.

**Consumidor productivo:** `SolfeusTrigger.dev` vía HTTP (`/api/omr/*`); no importa este paquete directamente.
