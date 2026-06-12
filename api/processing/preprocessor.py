"""Preprocesado de entrada: PDF→PNG y mejora PIL para fotos."""
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Dict, Optional

from api.config import IMAGEN_PREPROCESADA_DIR, PDF_DPI, MAX_IMAGE_PIXELS

try:
    from PIL import Image, ImageEnhance, ImageFilter
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


class ImagePreprocessor:
    """Convierte PDFs y prepara imágenes para OEMER."""

    def __init__(
        self,
        uploads_dir: Path,
        imagen_preprocesada_dir: Path | None = None,
    ):
        self.uploads_dir = uploads_dir
        self.imagen_preprocesada_dir = (
            imagen_preprocesada_dir or Path(IMAGEN_PREPROCESADA_DIR).resolve()
        )
        self.imagen_preprocesada_dir.mkdir(exist_ok=True)

    def convert_pdf_to_image(self, pdf_path: Path, dpi: int = PDF_DPI) -> Optional[Path]:
        """Primera página del PDF → PNG en uploads_dir."""
        try:
            from pdf2image import convert_from_path

            images = convert_from_path(
                str(pdf_path),
                first_page=1,
                last_page=1,
                dpi=dpi,
            )
            if not images:
                return None
            image_path = self.uploads_dir / f"{pdf_path.stem}.png"
            images[0].save(image_path, "PNG", compress_level=1)
            return image_path
        except ImportError:
            print("Warning: pdf2image no está instalado. Instala con: pip install pdf2image")
            return None
        except Exception as e:
            print("[OMR] convert_pdf_to_image excepción: %s" % e, flush=True)
            error_msg = str(e)
            if "poppler" in error_msg.lower() or "Unable to get page count" in error_msg:
                return None
            return None

    def preprocess_image_pil(self, image_path: Path) -> Path:
        """Mejora contraste/brillo/nitidez con PIL (solo fotos, no PDFs)."""
        if not HAS_PIL:
            return image_path
        try:
            img = Image.open(image_path)
            if img.mode != "L":
                img = img.convert("L")
            enhancer = ImageEnhance.Contrast(img)
            img = enhancer.enhance(1.8)
            enhancer = ImageEnhance.Brightness(img)
            import numpy as np
            img_array = np.array(img)
            mean_brightness = np.mean(img_array)
            if mean_brightness < 100:
                img = enhancer.enhance(1.2)
            elif mean_brightness > 200:
                img = enhancer.enhance(0.9)
            enhancer = ImageEnhance.Sharpness(img)
            img = enhancer.enhance(1.5)
            img_array = np.array(img)
            if np.var(img_array) > 500:
                img = img.filter(ImageFilter.MedianFilter(size=3))
            preprocessed_path = self.uploads_dir / f"{image_path.stem}_preprocessed.png"
            img.save(preprocessed_path, "PNG", optimize=False, compress_level=1)
            return preprocessed_path
        except Exception as e:
            print(f"Warning: Error en preprocesamiento de imagen: {e}")
            return image_path

    def save_preprocessed_image(self, file_path: Path, job_id: str) -> Dict:
        """
        Prepara imagen para OEMER sin ejecutarlo.
        PDF: convierte 1.ª página; foto: copia + PIL opcional.
        """
        file_path = Path(file_path).resolve()
        if not file_path.exists():
            return {"success": False, "error": "Archivo no existe: %s" % file_path}
        stem = file_path.stem
        is_pdf = file_path.suffix.lower() == ".pdf"
        folder_name = "%s_%s" % (stem, job_id)
        out_dir = self.imagen_preprocesada_dir / folder_name
        out_dir.mkdir(parents=True, exist_ok=True)
        print("[OMR] Carpeta imagen preprocesada: %s" % out_dir, flush=True)

        if is_pdf:
            print("[OMR] Convirtiendo PDF a imagen (DPI %d)..." % PDF_DPI, flush=True)
            img_path = self.convert_pdf_to_image(file_path, dpi=PDF_DPI)
            if not img_path or not Path(img_path).exists():
                return {
                    "success": False,
                    "error": "No se pudo convertir el PDF a imagen. Verifica pdf2image y Poppler.",
                }
            out_path = out_dir / (str(stem) + ".png")
            shutil.copy2(Path(img_path).resolve(), out_path)
            print("[OMR] Imagen guardada: %s" % out_path, flush=True)
        else:
            out_path = out_dir / file_path.name
            shutil.copy2(file_path, out_path)
            print("[OMR] Imagen copiada: %s" % out_path, flush=True)

        if not is_pdf and HAS_PIL and out_path.exists():
            try:
                preprocessed = self.preprocess_image_pil(out_path)
                if preprocessed != out_path and preprocessed.exists():
                    shutil.copy2(preprocessed, out_path)
                    try:
                        preprocessed.unlink()
                    except OSError:
                        pass
                    print("[OMR] Preprocesamiento PIL aplicado a %s" % out_path.name, flush=True)
            except Exception as e:
                print("[OMR] Preprocesamiento PIL omitido (se usa imagen original): %s" % e, flush=True)

        return {
            "success": True,
            "preprocessed_image_path": str(out_path.resolve()),
            "preprocessed_folder": str(out_dir.resolve()),
        }
