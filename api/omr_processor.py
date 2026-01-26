"""
Procesador OMR usando OEMER
"""
import os
import sys
import subprocess
import uuid
import shutil
from pathlib import Path
from typing import Dict, Optional
import time

try:
    from PIL import Image, ImageEnhance, ImageFilter
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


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
    
    def _convert_pdf_to_image(self, pdf_path: Path, dpi: int = 300) -> Optional[Path]:
        """
        Convierte la primera página del PDF a imagen con alta resolución
        
        Args:
            pdf_path: Ruta al archivo PDF
            dpi: Resolución en DPI (mayor = mejor calidad, default 300)
            
        Returns:
            Ruta a la imagen generada o None si falla
        """
        try:
            from pdf2image import convert_from_path
            
            # Convertir primera página con alta resolución para mejor precisión
            images = convert_from_path(
                str(pdf_path), 
                first_page=1, 
                last_page=1,
                dpi=dpi  # Alta resolución para mejor reconocimiento
            )
            if not images:
                return None
            
            # Guardar imagen
            image_path = self.uploads_dir / f"{pdf_path.stem}.png"
            images[0].save(image_path, "PNG", quality=95)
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
        
        # Verificar si es PDF y convertirlo
        if file_path.suffix.lower() == '.pdf':
            image_path = self._convert_pdf_to_image(file_path, dpi=300)  # Alta resolución
            if not image_path:
                return {
                    "success": False,
                    "error": "No se pudo convertir el PDF a imagen. Verifica que:\n1. pdf2image esté instalado: pip install pdf2image\n2. Poppler esté instalado y en PATH (pdftoppm -h debe funcionar)"
                }
        else:
            image_path = file_path
        
        # Preprocesar imagen para mejorar precisión
        processed_image_path = self._preprocess_image(image_path)
        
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
            
            # Construir comando OEMER (usar imagen preprocesada)
            cmd = [
                oemer_cmd,
                str(processed_image_path),
                "-o", str(job_output_dir)
            ]
            
            if use_tensorflow:
                cmd.append("--use-tf")
            
            if save_cache:
                cmd.append("--save-cache")
            
            if not deskew:
                cmd.append("--without-deskew")
            
            # Ejecutar OEMER
            # Asegurar que el directorio de trabajo sea el correcto
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=1800,  # 30 minutos máximo (aumentado para laptops más lentas)
                cwd=str(Path.cwd()),  # Directorio de trabajo actual
                shell=False  # No usar shell en Windows para evitar problemas
            )
            
            processing_time = time.time() - start_time
            
            if result.returncode != 0:
                error_msg = result.stderr if result.stderr else result.stdout
                # Mejorar mensaje de error
                if not error_msg:
                    error_msg = "Error desconocido al procesar con OEMER"
                return {
                    "success": False,
                    "error": f"Error al procesar con OEMER: {error_msg}",
                    "processing_time": processing_time
                }
            
            # Buscar archivos generados
            # Usar el nombre de la imagen original (sin _preprocessed)
            original_image_name = image_path.stem.replace('_preprocessed', '')
            musicxml_path = job_output_dir / f"{original_image_name}.musicxml"
            visualization_path = job_output_dir / f"{original_image_name}_overlay.png"
            
            # Si no existe con ese nombre exacto, buscar cualquier .musicxml
            if not musicxml_path.exists():
                musicxml_files = list(job_output_dir.glob("*.musicxml"))
                if musicxml_files:
                    musicxml_path = musicxml_files[0]
                else:
                    # Buscar también con extensión .xml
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
            
            # Convertir a rutas absolutas para evitar problemas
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
            return {
                "success": False,
                "error": "Timeout: El procesamiento tardó más de 30 minutos",
                "processing_time": time.time() - start_time
            }
        except Exception as e:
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

