# `api/processing/`

Lógica pura de transformación de partituras (sin HTTP ni estado de jobs).

| Módulo | Responsabilidad |
|--------|-----------------|
| `preprocessor.py` | PDF→PNG, PIL, resize |
| `musicxml_postprocess.py` | Corrección MusicXML con music21 |
| `oemer_runner.py` | Ejecutar OEMER (librería → fallback CLI) |
| `artifacts.py` | Localizar `.musicxml` y PNG de salida |

**No tocar aquí:** rutas FastAPI (`api/routers/`) ni jobs en memoria (`api/services/job_store.py`).
