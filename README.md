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
o
python -m streamlit run frontend_test/app.py
```

La interfaz estará disponible en: http://localhost:8501

## 📷 Flujo: imagen preprocesada y OEMER

1. **Subir archivo** (POST /api/omr/process): Si es PDF se convierte la primera página a PNG (200 DPI); si es imagen se copia. Todo se guarda en `imagen_preprocesada/<nombre_archivo>_<job_id>/`. El job queda en estado `image_ready` (OEMER aún no se ejecuta).
2. **Pasar a OEMER** (POST /api/omr/run-oemer/{job_id}): La API lanza en **background** una tarea que llama al ejecutable OEMER con esa imagen. OEMER es un proceso **síncrono**: la API espera hasta que termina (o hace timeout a 30 min). Mientras tanto el job está en `processing`; al acabar pasa a `completed` o `failed` y la salida (MusicXML + overlay) se guarda en **`salida_omr/<nombre_pdf>_<job_id>/`** (job_id es un ID corto de 5 caracteres).
3. **Consulta de estado** (GET /api/omr/status/{job_id}): La interfaz Streamlit consulta este endpoint; si el estado es `processing`, espera 3 minutos y vuelve a consultar automáticamente hasta que OEMER termine o falle.

## 📡 Endpoints de la API

### POST /api/omr/process
Sube y procesa una partitura.

**Parámetros:**
- `file`: Archivo (PDF, PNG, JPG, TIFF)
- `use_tensorflow`: bool (opcional, default: false)
- `save_cache`: bool (opcional, default: false)
- `deskew`: bool (opcional, default: true)

Los PDFs se convierten a imagen a **200 DPI** (mejor rendimiento y compatibilidad).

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

### GET /api/omr/completed
Devuelve la lista de jobs completados (job_id, name, musicxml_path, visualization_path).

## 📁 Estructura de Carpetas

```
OMR/
├── api/                    # API FastAPI
├── frontend_test/          # Interfaz Streamlit de prueba
├── uploads/                # Archivos subidos (se crea automáticamente)
├── imagen_preprocesada/    # Imágenes listas para OEMER (<nombre>_<job_id>/)
└── salida_omr/             # Resultados (<nombre_pdf>_<job_id>/)
```

## 🎵 Reproducir en SolfeusAIStudio (flujo manual)

Los archivos finales se guardan en **`salida_omr/<job_id>/`** (MusicXML e imagen). Para ver y reproducir la partitura en SolfeusAIStudio con el enfoque tipo [Scan2Notes](https://klang.io/es/scan2notes/) (partitura original + audio):

1. Copia **toda la carpeta** del job desde `OMR/salida_omr/<job_id>/` a `SolfeusAIStudio/SolfeusAIStudio/assets/<job_id>/`.
2. En la app, ve a **Reproducir música**: la partitura aparecerá en la biblioteca con la imagen original y playback desde el MusicXML.

No hace falta conectar la API de OMR a Solfeus; todo es copiar/pegar la carpeta en `assets`.

## ⚠️ Notas Importantes

1. **Primera ejecución**: OEMER descargará los modelos automáticamente (~10 minutos)
2. **GPU recomendada**: El procesamiento es mucho más rápido con GPU
3. **Tiempo de procesamiento**: 3-5 minutos (GPU) o 10-15 minutos (CPU)
4. **Formato de salida**: MusicXML (estándar para partituras)
5. **Caché**: Por defecto la API no usa `--save-cache` (evita problemas en entornos sin GPU). Si quieres acelerar repeticiones sobre la misma imagen, puedes activar `save_cache` al procesar.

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

