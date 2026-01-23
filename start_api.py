"""
Script para iniciar la API OMR
"""
import uvicorn
import sys
import os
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

