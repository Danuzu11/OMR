# `api/legacy/`

Código histórico retirado en la modularización v1.1.

## Eliminado

- **`process_image()`** — flujo todo-en-uno por CLI (no usado por `main.py` ni Trigger).
- **`_preprocess_image_opencv()`** — deskew OpenCV comentado/inactivo.

El flujo productivo es siempre:

1. `POST /api/omr/process` → `image_ready`
2. `POST /api/omr/run-oemer/{job_id}` → `processing` → `completed` | `failed`

Si necesitas recuperar `process_image`, consulta el historial git anterior a `omr-modularization-v1`.
