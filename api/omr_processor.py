"""
Re-export de compatibilidad.

El procesador vive en api.services.omr_processor. Este módulo evita romper
imports existentes (main legacy, tests, documentación).
"""
from api.services.omr_processor import OMRProcessor

__all__ = ["OMRProcessor"]
