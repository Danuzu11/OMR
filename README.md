# API OMR - Procesamiento de Partituras

API REST para procesamiento de partituras usando OEMER (Optical Music Recognition).

## 🚀 Instalación

### 1. Crear entorno virtual (Windows)

```powershell
# Crear entorno virtual
python -m venv venv

# Activar entorno virtual
.\venv\Scripts\Activate.ps1
```

### 2. Instalar dependencias

```powershell
pip install -r requirements.txt
```

**Solo CPU (sin GPU):** La API está configurada para usar siempre CPU. Si ves errores de `cublasLt64_12.dll` o CUDA al arrancar, fuerza el paquete solo CPU:

```powershell
pip uninstall onnxruntime-gpu -y
pip install onnxruntime
```

### 3. (Opcional) Instalar soporte para PDF

Si quieres procesar PDFs, instala pdf2image:

```powershell
# Primero instala poppler (necesario para pdf2image)
# Descarga desde: https://github.com/oschwartz10612/poppler-windows/releases
# O usa chocolatey:
choco install poppler

# Luego instala pdf2image
pip install pdf2image
```

## 🏃 Ejecución

### Iniciar la API

```powershell
# Desde la carpeta raíz del proyecto
cd OMR
python -m uvicorn api.main:app --reload --host 0.0.0.0 --port 8000
```

La API estará disponible en: http://localhost:8000

Documentación interactiva: http://localhost:8000/docs

## 📷 Flujo (integración SolfeusTrigger.dev)

1. **POST /api/omr/process** — Sube el PDF; primera página → PNG; job en `image_ready`.
2. **POST /api/omr/run-oemer/{job_id}** — Arranca OEMER en background; estado `processing`.
3. **GET /api/omr/status/{job_id}** — Polling hasta `completed` o `failed` (lo hace el worker Trigger).
4. **GET /api/omr/download/...** — El worker descarga MusicXML y visualización y los sube a **Supabase**.

## 📡 Endpoints expuestos

| Método | Ruta | Uso |
|--------|------|-----|
| GET | `/health` | Estado del servicio y de OEMER (`200 ok` / `503 degraded`) |
| GET | `/v1/models` | Compatibilidad OpenAI (cualquier `/v1/*` responde `200`) |
| POST | `/api/omr/process` | multipart `file` (PDF) |
| POST | `/api/omr/run-oemer/{job_id}` | JSON opcional `{ "without_deskew": true }` |
| GET | `/api/omr/status/{job_id}` | Estado del job |
| GET | `/api/omr/download/{job_id}/musicxml` | Tras `completed` |
| GET | `/api/omr/download/{job_id}/visualization` | Tras `completed` |

## 📁 Estructura de carpetas (v1.1 modular)

```
OMR/
├── api/
│   ├── main.py             # App FastAPI (wiring)
│   ├── routers/            # Rutas /api/omr/* (contrato Trigger)
│   ├── services/           # Jobs + OMRProcessor facade
│   ├── processing/         # Preprocesado, OEMER, MusicXML
│   ├── config.py
│   └── omr_processor.py    # Re-export compatibilidad
├── tools/
│   ├── run_concurrent_e2e.py   # Prueba 2 PDFs + polling
│   └── sample_pdfs/            # PDFs locales de prueba
├── Dockerfile
├── start_api.py            # Dev; --with-e2e para E2E automático
├── uploads/                # runtime
├── imagen_preprocesada/    # runtime
└── salida_omr/             # runtime (jobs)
```

Cada carpeta bajo `api/` y `tools/` tiene su **README** con el objetivo del módulo.

## 🧪 Pruebas E2E (2 partituras concurrentes)

OEMER tarda **3–7 min** en CPU. El script hace polling cada 30 s:

```powershell
# Terminal 1 — API
python start_api.py

# Terminal 2 — E2E (coloca 2 PDF en tools/sample_pdfs/)
python tools/run_concurrent_e2e.py

# O todo junto:
python start_api.py --with-e2e
```

Ver `tools/README.md` para opciones (`--poll-interval`, `--pdf`, etc.).

## 🎵 Reproducir en SolfeusAIStudio

Los archivos finales (MusicXML e imagen de visualización) se suben al procesar el PDF desde la app (Trigger + Supabase). En **Reproducir música** las partituras aparecen con la imagen desde el bucket `omr-visualization` de Supabase y playback desde el MusicXML.

## ⚠️ Notas Importantes

1. **Primera ejecución**: OEMER descargará los modelos automáticamente (~10 minutos)
2. **CPU**: Esta API fuerza CPU (sin GPU en servidor típico).
3. **Tiempo de procesamiento**: en CPU suele ser varios minutos por partitura.
4. **Formato de salida**: MusicXML (estándar para partituras)
5. Los archivos definitivos del producto viven en **Supabase**; este servicio solo procesa y sirve descargas temporales al worker.

## 🔧 Troubleshooting

### Error: "oemer no está instalado"
```powershell
pip install oemer
```

### Error al procesar PDF
Instala pdf2image y poppler (ver sección de instalación).

### La API no responde
Verifica que esté corriendo en el puerto 8000 y que no haya conflictos.

### OEMER tarda mucho
Es normal en la primera ejecución (descarga de modelos). En CPU puede tardar 10-15 minutos.

### "OEMER falló sin mensaje" (código 1)
Suele deberse a imagen muy grande o poca memoria. Mira la **terminal donde corre la API** para ver stderr/stdout de OEMER. Las imágenes de PDF se redimensionan automáticamente; si sigue fallando, prueba con un PDF de una sola página o menor tamaño.

### AssertionError en "Extracting stafflines" (line.label == LineLabel)
Ocurre cuando OEMER no reconoce bien las líneas del pentagrama (p. ej. por preprocesamiento demasiado fuerte o resolución rara). La API usa **200 DPI** para PDF y **no aplica** contraste/nitidez PIL a PDFs (sí a fotos). Fotos se redimensionan a máximo **2400 px**. Si el error persiste con un PDF concreto, prueba con otra partitura o con una página recortada.

