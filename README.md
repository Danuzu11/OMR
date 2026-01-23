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

### Iniciar la interfaz de prueba

En otra terminal:

```powershell
# Activar entorno virtual si no está activo
.\venv\Scripts\Activate.ps1

# Ejecutar Streamlit
streamlit run frontend_test/app.py
```

La interfaz estará disponible en: http://localhost:8501

## 📡 Endpoints de la API

### POST /api/omr/process
Sube y procesa una partitura.

**Parámetros:**
- `file`: Archivo (PDF, PNG, JPG, TIFF)
- `use_tensorflow`: bool (opcional, default: false)
- `save_cache`: bool (opcional, default: false)
- `deskew`: bool (opcional, default: true)

**Respuesta:**
```json
{
  "success": true,
  "job_id": "uuid-del-job",
  "message": "Procesamiento iniciado...",
  "status": "pending"
}
```

### GET /api/omr/status/{job_id}
Obtiene el estado de un job.

**Respuesta:**
```json
{
  "job_id": "uuid",
  "status": "completed",
  "musicxml_path": "ruta/al/archivo.musicxml",
  "visualization_path": "ruta/a/visualizacion.png",
  "processing_time": 245.5
}
```

### GET /api/omr/result/{job_id}
Obtiene el resultado completo (incluye contenido del MusicXML).

### GET /api/omr/download/{job_id}/{file_type}
Descarga un archivo del resultado.
- `file_type`: "musicxml" o "visualization"

## 📁 Estructura de Carpetas

```
OMR/
├── api/                    # API FastAPI
├── frontend_test/          # Interfaz Streamlit de prueba
├── uploads/                # Archivos subidos (se crea automáticamente)
└── results/                # Resultados (se crea automáticamente)
```

## ⚠️ Notas Importantes

1. **Primera ejecución**: OEMER descargará los modelos automáticamente (~10 minutos)
2. **GPU recomendada**: El procesamiento es mucho más rápido con GPU
3. **Tiempo de procesamiento**: 3-5 minutos (GPU) o 10-15 minutos (CPU)
4. **Formato de salida**: MusicXML (estándar para partituras)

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

