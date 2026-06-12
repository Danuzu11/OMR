"""
Configuración central del servicio OMR (rutas, timeouts, DPI).

Un solo lugar para constantes usadas por preprocessor, oemer_runner y el procesador.
"""
from pathlib import Path

# Rutas de trabajo (relativas al cwd = raíz OMR/)
UPLOADS_DIR = "uploads"
RESULTS_DIR = "salida_omr"
IMAGEN_PREPROCESADA_DIR = "imagen_preprocesada"

# PDF → PNG
PDF_DPI = 200

# Fotos muy grandes
MAX_IMAGE_PIXELS = 2400

# OEMER subprocess
OEMER_TIMEOUT_SECONDS = 1800  # 30 min
OEMER_OMP_THREADS_FALLBACK = "4"

# Resolución de ejecutable OEMER
def venv_oemer_candidates() -> list[Path]:
    import sys
    scripts = Path(sys.executable).parent / "Scripts"
    return [scripts / "oemer.exe", scripts / "oemer"]
