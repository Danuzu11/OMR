"""
Funciones para reproducir y comparar MusicXML: OEMER puro vs music21 corregido.

- Mantiene dos carpetas: raw (XML que devuelve OEMER) y corrected (el que corrige music21).
- No modifica omr_processor; trabaja sobre results_dir y job_id una vez el job está completado.
- Reproducción vía music21: MusicXML -> MIDI para poder comparar ambos en el navegador o reproductor.
"""
from pathlib import Path
from typing import Optional, Tuple
import shutil

# Nombres de subcarpetas bajo results_dir
RAW_SUBDIR = "raw"
CORRECTED_SUBDIR = "corrected"


def ensure_raw_and_corrected_folders(results_dir: Path) -> Tuple[Path, Path]:
    """Crea results_dir/raw y results_dir/corrected si no existen. Devuelve (path_raw, path_corrected)."""
    results_dir = Path(results_dir).resolve()
    raw_dir = results_dir / RAW_SUBDIR
    corrected_dir = results_dir / CORRECTED_SUBDIR
    raw_dir.mkdir(parents=True, exist_ok=True)
    corrected_dir.mkdir(parents=True, exist_ok=True)
    return raw_dir, corrected_dir


def get_raw_and_corrected_paths_in_job(results_dir: Path, job_id: str) -> Tuple[Optional[Path], Optional[Path]]:
    """
    Busca dentro de results_dir/job_id los .musicxml.
    - raw: el que NO tiene '_corrected' en el nombre (salida OEMER pura).
    - corrected: el que tiene '_corrected' (salida music21), o None si no existe.
    """
    job_dir = Path(results_dir).resolve() / job_id
    if not job_dir.is_dir():
        return None, None
    raw_path = None
    corrected_path = None
    for p in job_dir.glob("*.musicxml"):
        if "_corrected" in p.stem:
            corrected_path = p
        else:
            raw_path = p
    for p in job_dir.glob("*.xml"):
        if p.suffix.lower() == ".xml" and p not in list(job_dir.glob("*.musicxml")):
            if "_corrected" in p.stem:
                corrected_path = p
            elif raw_path is None:
                raw_path = p
    return raw_path, corrected_path


def copy_job_to_raw_and_corrected_folders(results_dir: Path, job_id: str) -> Tuple[Optional[Path], Optional[Path]]:
    """
    Copia el XML crudo de OEMER a results_dir/raw/job_id.musicxml y el corregido por music21
    a results_dir/corrected/job_id.musicxml. Crea las carpetas si no existen.
    Devuelve (path_raw_copia, path_corrected_copia); si no hay corrected, la segunda es None.
    """
    raw_dir, corrected_dir = ensure_raw_and_corrected_folders(results_dir)
    raw_src, corrected_src = get_raw_and_corrected_paths_in_job(results_dir, job_id)
    dest_raw = raw_dir / f"{job_id}.musicxml"
    dest_corrected = corrected_dir / f"{job_id}.musicxml"
    out_raw = None
    out_corrected = None
    if raw_src and raw_src.exists():
        shutil.copy2(raw_src, dest_raw)
        out_raw = dest_raw
    if corrected_src and corrected_src.exists():
        shutil.copy2(corrected_src, dest_corrected)
        out_corrected = dest_corrected
    elif raw_src and raw_src.exists():
        shutil.copy2(raw_src, dest_corrected)
        out_corrected = dest_corrected
    return out_raw, out_corrected


def get_raw_xml_path(results_dir: Path, job_id: str) -> Optional[Path]:
    """Devuelve la ruta al XML crudo (OEMER): primero en raw/job_id.musicxml, si no en job_id/*.musicxml."""
    raw_dir = Path(results_dir).resolve() / RAW_SUBDIR
    p = raw_dir / f"{job_id}.musicxml"
    if p.exists():
        return p
    raw_in_job, _ = get_raw_and_corrected_paths_in_job(results_dir, job_id)
    return raw_in_job


def get_corrected_xml_path(results_dir: Path, job_id: str) -> Optional[Path]:
    """Devuelve la ruta al XML corregido por music21: primero en corrected/job_id.musicxml, si no en job_id/*_corrected.musicxml."""
    corrected_dir = Path(results_dir).resolve() / CORRECTED_SUBDIR
    p = corrected_dir / f"{job_id}.musicxml"
    if p.exists():
        return p
    _, corrected_in_job = get_raw_and_corrected_paths_in_job(results_dir, job_id)
    return corrected_in_job


def list_available_jobs_from_folders(results_dir: Path) -> list:
    """
    Lista los job_id que tienen al menos un XML en salida_omr/raw/ o salida_omr/corrected/.
    Así puedes elegir partituras ya creadas en disco aunque la API se haya reiniciado.
    Devuelve [{"job_id": "...", "name": "..."}, ...]; name = job_id (o stem del archivo en job_dir si existe).
    """
    results_dir = Path(results_dir).resolve()
    raw_dir = results_dir / RAW_SUBDIR
    corrected_dir = results_dir / CORRECTED_SUBDIR
    seen = set()
    out = []
    for d in (raw_dir, corrected_dir):
        if not d.is_dir():
            continue
        for f in d.glob("*.musicxml"):
            job_id = f.stem
            if job_id in seen:
                continue
            seen.add(job_id)
            job_dir = results_dir / job_id
            name = job_id
            if job_dir.is_dir():
                for x in job_dir.glob("*.musicxml"):
                    if "_corrected" not in x.stem:
                        name = x.stem
                        break
            out.append({"job_id": job_id, "name": name})
    out.sort(key=lambda x: (x["name"].lower(), x["job_id"]))
    return out


def get_preprocessed_image_path(imagen_preprocesada_dir: Path, job_id: str) -> Optional[Path]:
    """Busca una imagen preprocesada para job_id: carpeta que termina en _<job_id> y contiene un .png."""
    base = Path(imagen_preprocesada_dir).resolve()
    if not base.is_dir():
        return None
    suffix = "_" + job_id
    for folder in base.iterdir():
        if folder.is_dir() and folder.name.endswith(suffix):
            for f in folder.glob("*.png"):
                return f
            for f in folder.glob("*.jpg"):
                return f
    return None


def musicxml_to_midi_bytes(musicxml_path: Path) -> Tuple[Optional[bytes], Optional[str]]:
    """
    Convierte un archivo MusicXML a MIDI usando music21.
    Retorna (bytes_del_midi, None) si ok, (None, mensaje_error) si falla.
    """
    try:
        from music21 import converter
        import tempfile
    except ImportError as e:
        return None, "music21 no instalado: %s" % e
    try:
        score = converter.parse(str(musicxml_path))
        with tempfile.NamedTemporaryFile(suffix=".mid", delete=False) as tmp:
            tmp_path = tmp.name
        try:
            score.write("midi", fp=tmp_path)
            with open(tmp_path, "rb") as f:
                return f.read(), None
        finally:
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except Exception:
                pass
    except Exception as e:
        import traceback
        traceback.print_exc()
        return None, str(e)
