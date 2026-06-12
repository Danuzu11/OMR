"""Localización de archivos generados por OEMER en la carpeta del job."""
from pathlib import Path
from typing import Optional, Tuple

from api.processing.musicxml_postprocess import postprocess_music21


def find_musicxml_path(job_output_dir: Path, original_stem: str, image_stem: str) -> Path:
    """Busca el .musicxml generado (varios nombres posibles)."""
    candidates = [
        job_output_dir / f"{original_stem}.musicxml",
        job_output_dir / f"{image_stem}.musicxml",
    ]
    for path in candidates:
        if path.exists():
            return path
    for pattern in ("*.musicxml", "*.xml"):
        files = list(job_output_dir.glob(pattern))
        if files:
            return files[0]
    return candidates[0]


def find_visualization_path(job_output_dir: Path, original_stem: str) -> Optional[Path]:
    """Busca PNG de visualización (overlay, teaser o cualquier PNG)."""
    viz_path = job_output_dir / f"{original_stem}_overlay.png"
    if viz_path.exists():
        return viz_path
    for p in job_output_dir.glob("*overlay*.png"):
        return p
    pngs = list(job_output_dir.glob("*.png"))
    return pngs[0] if pngs else None


def resolve_output_artifacts(
    job_output_dir: Path,
    image_path: Path,
    apply_music21: bool = True,
) -> Tuple[Optional[Path], Optional[Path]]:
    """
    Localiza MusicXML y visualización; opcionalmente aplica corrección music21.
    Retorna (musicxml_path | None, viz_path | None).
    """
    original_stem = image_path.stem
    musicxml_path = find_musicxml_path(job_output_dir, original_stem, image_path.stem)

    if apply_music21 and musicxml_path.exists():
        corrected = postprocess_music21(musicxml_path, job_output_dir, original_stem)
        if corrected and corrected.exists():
            musicxml_path = corrected

    viz_path = find_visualization_path(job_output_dir, original_stem)
    if not viz_path:
        pngs = list(job_output_dir.glob("*.png"))
        viz_path = pngs[0] if pngs else None

    mxl = musicxml_path if musicxml_path.exists() else None
    return mxl, viz_path
