"""Post-procesado MusicXML con music21 tras OEMER."""
import sys
from pathlib import Path
from typing import Optional

from music21 import converter


def postprocess_music21(
    musicxml_path: Path,
    job_output_dir: Path,
    image_name: str,
) -> Optional[Path]:
    """
    Parsea MusicXML, aplica makeNotation y escribe *_corrected.musicxml.
    Devuelve None si falla (se usa el XML original).
    """
    try:
        score = converter.parse(str(musicxml_path))
        score.makeNotation(inPlace=True)
        corrected_path = job_output_dir / f"{image_name}_corrected.musicxml"
        score.write("musicxml", fp=str(corrected_path))
        return corrected_path
    except Exception as e:
        print(
            "[OMR] music21 post-procesamiento falló, usando MusicXML original:",
            e,
            file=sys.stderr,
        )
        return None
