# `tools/` — pruebas E2E del servicio OMR

Scripts de cliente HTTP contra la API en ejecución (no requieren Trigger ni Supabase).

## Requisitos

1. API OMR corriendo en `http://localhost:8000` (ver `python start_api.py`).
2. Dos PDFs de partitura en `tools/sample_pdfs/` (o rutas explícitas con `--pdf`).

## Prueba concurrente (2 documentos)

OEMER tarda **3–7 minutos** por partitura en CPU. El script hace **polling** cada 30 s hasta `completed` o `failed`.

```powershell
cd OMR
python tools/run_concurrent_e2e.py
```

Opciones:

```powershell
python tools/run_concurrent_e2e.py --api-url http://localhost:8000 --poll-interval 30 --max-wait-minutes 45
python tools/run_concurrent_e2e.py --pdf tools/sample_pdfs/a.pdf --pdf tools/sample_pdfs/b.pdf
```

## Arrancar API + E2E automático

```powershell
python start_api.py --with-e2e
```

Espera a que `/` responda y lanza la prueba concurrente en segundo plano (usa PDFs en `sample_pdfs/`).

## Salida esperada

- Cada job: `job_id`, estados intermedios (`image_ready` → `processing` → `completed`).
- Descarga de MusicXML verificada (tamaño > 0, cabecera XML).
- Código de salida `0` si ambos jobs completan con XML.
