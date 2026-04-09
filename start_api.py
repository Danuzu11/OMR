"""
Script para iniciar la API OMR.
Forzamos uso de CPU (nunca GPU) antes de cargar ningún módulo que use ONNX/CUDA.
"""
import os
import sys

# OBLIGATORIO: forzar CPU antes de que se importe onnxruntime/oemer
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["ORT_USE_CUDA"] = "0"

import uvicorn
from pathlib import Path

# Asegurar que estamos en el directorio correcto
project_root = Path(__file__).parent
os.chdir(project_root)

if __name__ == "__main__":
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )

