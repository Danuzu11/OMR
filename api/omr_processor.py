"""
Procesador OMR usando OEMER
"""
import os
import sys
import subprocess
import uuid
import shutil
import tempfile
from pathlib import Path
from typing import Dict, Optional
import time

try:
    from PIL import Image, ImageEnhance, ImageFilter
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


def _postprocess_music21(musicxml_path: Path, job_output_dir: Path, image_name: str) -> Optional[Path]:
    """
    Post-procesa el MusicXML generado con music21 para corregir inconsistencias,
    voces y notación. Si tiene éxito devuelve la ruta al archivo corregido.
    """
    try:
        from music21 import converter
        score = converter.parse(str(musicxml_path))
        score.makeNotation(inPlace=True)
        corrected_path = job_output_dir / f"{image_name}_corrected.musicxml"
        score.write("musicxml", fp=str(corrected_path))
        return corrected_path
    except Exception as e:
        import logging
        logging.getLogger(__name__).warning("music21 post-procesamiento falló, usando MusicXML original: %s", e)
        return None


class OMRProcessor:
    """Clase para procesar imágenes de partituras usando OEMER"""
    
    def __init__(self, uploads_dir: str = "uploads", results_dir: str = "results"):
        """
        Inicializa el procesador OMR
        
        Args:
            uploads_dir: Directorio donde se guardan los archivos subidos
            results_dir: Directorio donde se guardan los resultados
        """
        self.uploads_dir = Path(uploads_dir).resolve()
        self.results_dir = Path(results_dir).resolve()
        self.uploads_dir.mkdir(exist_ok=True)
        self.results_dir.mkdir(exist_ok=True)
        
        # Diccionario para trackear jobs
        self.jobs: Dict[str, Dict] = {}
        
        # Verificar que oemer esté disponible
        self._verify_oemer_installation()
    
    def _verify_oemer_installation(self):
        """Verifica que OEMER esté instalado y disponible"""
        oemer_cmd = shutil.which("oemer")
        if not oemer_cmd:
            venv_scripts = Path(sys.executable).parent / "Scripts" / "oemer.exe"
            if not venv_scripts.exists():
                venv_scripts = Path(sys.executable).parent / "Scripts" / "oemer"
                if not venv_scripts.exists():
                    print("Warning: OEMER no encontrado. Asegúrate de que esté instalado: pip install oemer")

    # MEJORA: preprocesamiento OpenCV para fotos reales sin GPU (solo si deskew=True)
    def preprocess_image_opencv(self, image_path: Path) -> Optional[Path]:
        """
        Preprocesa imagen con OpenCV: grayscale → deskew (minAreaRect) → equalizeHist → fastNlMeansDenoising.
        Devuelve ruta a archivo temporal preprocesado o None si falla.
        """
        try:
            import cv2
            import numpy as np
        except ImportError:
            return None
        img = cv2.imread(str(image_path))
        if img is None:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        coords = np.column_stack(np.where(gray > 0))
        if coords.size == 0:
            out = gray
        else:
            angle = cv2.minAreaRect(coords)[-1]
            if angle < -45:
                angle = 90 + angle
            elif angle > 45:
                angle = angle - 90
            (h, w) = gray.shape
            center = (w // 2, h // 2)
            M = cv2.getRotationMatrix2D(center, angle, 1.0)
            out = cv2.warpAffine(gray, M, (w, h), borderMode=cv2.BORDER_REPLICATE)
        out = cv2.equalizeHist(out)
        # Rendimiento CPU: denoising más ligero (h menor, ventanas más pequeñas)
        out = cv2.fastNlMeansDenoising(out, None, h=6, templateWindowSize=5, searchWindowSize=15)
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp_path = Path(tmp.name)
        tmp.close()
        cv2.imwrite(str(tmp_path), out)
        return tmp_path

    def _resize_if_too_large(self, image_path: Path, max_pixels: int = 2400) -> Optional[Path]:
        """Redimensiona la imagen si supera max_pixels en algún lado; mejora rendimiento en CPU."""
        if not HAS_PIL:
            return None
        try:
            img = Image.open(image_path)
            w, h = img.size
            if w <= max_pixels and h <= max_pixels:
                return None
            ratio = min(max_pixels / w, max_pixels / h)
            new_size = (int(w * ratio), int(h * ratio))
            try:
                resample = Image.Resampling.LANCZOS
            except AttributeError:
                resample = Image.LANCZOS
            img = img.resize(new_size, resample)
            tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
            tmp_path = Path(tmp.name)
            tmp.close()
            img.save(tmp_path, "PNG", compress_level=1)
            return tmp_path
        except Exception:
            return None

    def _preprocess_image(self, image_path: Path) -> Path:
        """
        Preprocesa la imagen para mejorar la precisión del OMR
        
        Aplica mejoras de contraste, nitidez y reducción de ruido
        para que OEMER pueda reconocer mejor los símbolos musicales.
        
        Args:
            image_path: Ruta a la imagen original
            
        Returns:
            Ruta a la imagen preprocesada
        """
        if not HAS_PIL:
            return image_path  # Si no hay PIL, devolver imagen original
        
        try:
            # Abrir imagen
            img = Image.open(image_path)
            
            # Convertir a escala de grises si es necesario
            if img.mode != 'L':
                img = img.convert('L')
            
            # Mejorar contraste (importante para distinguir líneas del pentagrama)
            enhancer = ImageEnhance.Contrast(img)
            img = enhancer.enhance(1.8)  # Aumentar contraste 80%
            
            # Mejorar brillo si la imagen está muy oscura
            enhancer = ImageEnhance.Brightness(img)
            # Ajustar brillo según la media de la imagen
            import numpy as np
            img_array = np.array(img)
            mean_brightness = np.mean(img_array)
            if mean_brightness < 100:  # Imagen oscura
                img = enhancer.enhance(1.2)  # Aumentar brillo 20%
            elif mean_brightness > 200:  # Imagen muy clara
                img = enhancer.enhance(0.9)  # Reducir brillo 10%
            
            # Mejorar nitidez (importante para notas y símbolos)
            enhancer = ImageEnhance.Sharpness(img)
            img = enhancer.enhance(1.5)  # Aumentar nitidez 50%
            
            # Aplicar filtro para reducir ruido (muy suave para no perder detalles)
            # Solo si la imagen tiene mucho ruido
            img_array = np.array(img)
            # Calcular varianza como medida de ruido
            variance = np.var(img_array)
            if variance > 500:  # Mucho ruido
                img = img.filter(ImageFilter.MedianFilter(size=3))
            
            # Guardar imagen preprocesada con alta calidad
            preprocessed_path = self.uploads_dir / f"{image_path.stem}_preprocessed.png"
            img.save(preprocessed_path, "PNG", optimize=False, compress_level=1)
            
            return preprocessed_path
        except Exception as e:
            print(f"Warning: Error en preprocesamiento de imagen: {e}")
            return image_path  # Si falla, devolver imagen original
    
    def _convert_pdf_to_image(self, pdf_path: Path, dpi: int = 200) -> Optional[Path]:
        """
        Convierte la primera página del PDF a imagen.
        DPI 200 por defecto para mejor rendimiento en CPU (menos píxeles).
        """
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
            # FIX: PNG no usa quality=; usar compress_level (0-9). 1 = rápido y tamaño razonable
            images[0].save(image_path, "PNG", compress_level=1)
            return image_path

        except ImportError:
            # Si pdf2image no está instalado, intentar con otra librería
            print("Warning: pdf2image no está instalado. Instala con: pip install pdf2image")
            return None
        except Exception as e:
            error_msg = str(e)
            # Mejorar mensaje de error si es problema de poppler
            if "poppler" in error_msg.lower() or "Unable to get page count" in error_msg:
                return None  # Retornar None para que se muestre el mensaje de error mejorado
            print(f"Error al convertir PDF: {e}")
            return None
    
    def process_image(
        self, 
        file_path: Path, 
        job_id: str,
        use_tensorflow: bool = False,
        save_cache: bool = False,
        deskew: bool = True
    ) -> Dict:
        """
        Procesa una imagen de partitura usando OEMER
        
        Args:
            file_path: Ruta al archivo (imagen o PDF)
            job_id: ID único del job
            use_tensorflow: Usar TensorFlow en lugar de Onnxruntime
            save_cache: Guardar cache del modelo
            deskew: Habilitar corrección de inclinación
            
        Returns:
            Diccionario con el resultado del procesamiento
        """
        start_time = time.time()
        
        # Verificar si es PDF y convertirlo (DPI 200 = mejor rendimiento en CPU)
        is_pdf = file_path.suffix.lower() == '.pdf'
        if is_pdf:
            image_path = self._convert_pdf_to_image(file_path, dpi=200)
            if not image_path:
                return {
                    "success": False,
                    "error": "No se pudo convertir el PDF a imagen. Verifica que:\n1. pdf2image esté instalado: pip install pdf2image\n2. Poppler esté instalado y en PATH (pdftoppm -h debe funcionar)"
                }
        else:
            image_path = file_path

        original_stem = image_path.stem
        # Rendimiento CPU: redimensionar fotos muy grandes (PDF ya limitado por DPI 200)
        resized_path = None
        if not is_pdf:
            resized_path = self._resize_if_too_large(image_path, max_pixels=2400)
            if resized_path is not None:
                image_path = resized_path
        # FIX: OpenCV solo para fotos, no para PDF. PDFs ya están limpios; evita errores y acelera.
        preprocessed_path = None
        if deskew and not is_pdf:
            preprocessed_path = self.preprocess_image_opencv(image_path)
            if preprocessed_path is not None:
                image_path = preprocessed_path

        # Preparar directorio de salida para este job
        job_output_dir = self.results_dir / job_id
        job_output_dir.mkdir(exist_ok=True)

        try:
            # Encontrar el comando oemer
            # Primero intentar encontrar en el PATH
            oemer_cmd = shutil.which("oemer")
            
            # Si no está en PATH, buscar en el venv actual
            if not oemer_cmd:
                venv_scripts = Path(sys.executable).parent / "Scripts" / "oemer.exe"
                if venv_scripts.exists():
                    oemer_cmd = str(venv_scripts)
                else:
                    # Intentar sin extensión en Linux/Mac o si está en PATH pero sin .exe
                    venv_scripts_no_ext = Path(sys.executable).parent / "Scripts" / "oemer"
                    if venv_scripts_no_ext.exists():
                        oemer_cmd = str(venv_scripts_no_ext)
                    else:
                        # Último recurso: intentar el comando directo
                        oemer_cmd = "oemer"
            
            # Construir comando OEMER (usar imagen original o preprocesada con OpenCV si deskew=True)
            cmd = [
                oemer_cmd,
                str(image_path),
                "-o", str(job_output_dir)
            ]

            if use_tensorflow:
                cmd.append("--use-tf")

            if save_cache:
                cmd.append("--save-cache")

            if not deskew:
                cmd.append("--without-deskew")

            # MEJORA: forzar CPU y aprovechar todos los núcleos para mejor rendimiento
            env = os.environ.copy()
            env["CUDA_VISIBLE_DEVICES"] = ""
            try:
                env["OMP_NUM_THREADS"] = str(os.cpu_count() or 4)
            except Exception:
                env["OMP_NUM_THREADS"] = "4"

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=1800,
                cwd=str(Path.cwd()),
                shell=False,
                env=env,
            )
            
            processing_time = time.time() - start_time
            
            if result.returncode != 0:
                for p in (preprocessed_path, resized_path):
                    if p is not None and p.exists():
                        try:
                            p.unlink()
                        except OSError:
                            pass
                error_msg = result.stderr if result.stderr else result.stdout
                if not error_msg:
                    error_msg = "Error desconocido al procesar con OEMER"
                return {
                    "success": False,
                    "error": f"Error al procesar con OEMER: {error_msg}",
                    "processing_time": processing_time
                }

            # Buscar archivos generados (usar original_stem para nombres predecibles)
            musicxml_path = job_output_dir / f"{original_stem}.musicxml"
            visualization_path = job_output_dir / f"{original_stem}_overlay.png"
            if not musicxml_path.exists():
                musicxml_path = job_output_dir / f"{image_path.stem}.musicxml"
            if not musicxml_path.exists():
                musicxml_files = list(job_output_dir.glob("*.musicxml"))
                if musicxml_files:
                    musicxml_path = musicxml_files[0]
                else:
                    xml_files = list(job_output_dir.glob("*.xml"))
                    if xml_files:
                        musicxml_path = xml_files[0]

            # Buscar visualización
            if not visualization_path.exists():
                overlay_files = list(job_output_dir.glob("*overlay*.png"))
                if overlay_files:
                    visualization_path = overlay_files[0]
                else:
                    # Buscar cualquier imagen PNG en el directorio
                    png_files = list(job_output_dir.glob("*.png"))
                    if png_files:
                        # Preferir archivos que contengan "overlay" o "visualization"
                        for png in png_files:
                            if "overlay" in png.name.lower() or "visualization" in png.name.lower():
                                visualization_path = png
                                break
                        else:
                            visualization_path = png_files[0]

            # MEJORA: post-procesamiento obligatorio con music21 para corregir notación
            if musicxml_path.exists():
                corrected = _postprocess_music21(musicxml_path, job_output_dir, original_stem)
                if corrected is not None and corrected.exists():
                    musicxml_path = corrected

            for p in (preprocessed_path, resized_path):
                if p is not None and p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass

            musicxml_abs = str(musicxml_path.resolve()) if musicxml_path.exists() else None
            viz_abs = str(visualization_path.resolve()) if visualization_path.exists() else None

            return {
                "success": True,
                "musicxml_path": musicxml_abs,
                "visualization_path": viz_abs,
                "processing_time": processing_time,
                "output": result.stdout
            }

        except subprocess.TimeoutExpired:
            for p in (preprocessed_path, resized_path):
                if p is not None and p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass
            return {
                "success": False,
                "error": "Timeout: El procesamiento tardó más de 30 minutos",
                "processing_time": time.time() - start_time
            }
        except Exception as e:
            for p in (preprocessed_path, resized_path):
                if p is not None and p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass
            return {
                "success": False,
                "error": f"Excepción: {str(e)}",
                "processing_time": time.time() - start_time
            }
    
    def create_job(self, file_path: Path) -> str:
        """
        Crea un nuevo job de procesamiento
        
        Args:
            file_path: Ruta al archivo a procesar
            
        Returns:
            job_id único
        """
        job_id = str(uuid.uuid4())
        self.jobs[job_id] = {
            "status": "pending",
            "file_path": str(file_path),
            "created_at": time.time()
        }
        return job_id
    
    def get_job_status(self, job_id: str) -> Optional[Dict]:
        """Obtiene el estado de un job"""
        return self.jobs.get(job_id)
    
    def update_job(self, job_id: str, **kwargs):
        """Actualiza un job"""
        if job_id in self.jobs:
            self.jobs[job_id].update(kwargs)

