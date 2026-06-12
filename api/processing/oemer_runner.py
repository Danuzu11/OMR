"""Ejecución de OEMER: librería Python con fallback a CLI subprocess."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

from api.config import (
    OEMER_TIMEOUT_SECONDS,
    OEMER_OMP_THREADS_FALLBACK,
    venv_oemer_candidates,
)
from api.processing.artifacts import resolve_output_artifacts
from api.processing.musicxml_postprocess import postprocess_music21


def resolve_oemer_command() -> str:
    """Ruta al ejecutable OEMER (PATH o Scripts del venv)."""
    oemer_cmd = shutil.which("oemer")
    if oemer_cmd:
        return oemer_cmd
    for candidate in venv_oemer_candidates():
        if candidate.exists():
            return str(candidate)
    return "oemer"


def verify_oemer_installation() -> None:
    """Imprime warning si OEMER no está en PATH ni en el venv."""
    if shutil.which("oemer"):
        return
    for candidate in venv_oemer_candidates():
        if candidate.exists():
            return
    print("Warning: OEMER no encontrado. Asegúrate de que esté instalado: pip install oemer")


def _oemer_cpu_env() -> dict:
    env = os.environ.copy()
    env["CUDA_VISIBLE_DEVICES"] = ""
    try:
        env["OMP_NUM_THREADS"] = str(os.cpu_count() or 4)
    except Exception:
        env["OMP_NUM_THREADS"] = OEMER_OMP_THREADS_FALLBACK
    return env


def run_oemer_library(
    image_path: Path,
    job_output_dir: Path,
    use_without_deskew: bool,
) -> Tuple[bool, Optional[Path], Optional[Path], str]:
    """
    OEMER como librería Python.
    Retorna (success, musicxml_path, viz_path, error_msg).
    """
    try:
        from argparse import Namespace
        from oemer.ete import extract, clear_data
        from oemer import layers
    except ImportError as e:
        return False, None, None, "oemer no importable como librería: %s" % e

    try:
        clear_data()
        args = Namespace(
            img_path=str(image_path.resolve()),
            output_path=str(job_output_dir.resolve()),
            use_tf=False,
            save_cache=False,
            without_deskew=use_without_deskew,
        )
        out_path = extract(args)
        if not out_path or not Path(out_path).exists():
            return False, None, None, "OEMER no generó MusicXML"
        musicxml_path = Path(out_path)
        original_stem = image_path.stem
        corrected = postprocess_music21(musicxml_path, job_output_dir, original_stem)
        if corrected and corrected.exists():
            musicxml_path = corrected
        try:
            img_layer = layers.get_layer("original_image")
        except Exception as e:
            print("[OMR] No se pudo leer layer original_image de oemer:", e, file=sys.stderr)
            img_layer = None
        if img_layer is not None:
            try:
                import cv2
                score_img_path = job_output_dir / "score_image.png"
                cv2.imwrite(str(score_img_path), img_layer)
            except Exception:
                pass
        viz_path = job_output_dir / f"{original_stem}_teaser.png"
        if not viz_path.exists():
            for p in job_output_dir.glob("*.png"):
                viz_path = p
                break
        return True, musicxml_path, viz_path, ""
    except Exception as e:
        import traceback
        traceback.print_exc()
        return False, None, None, str(e)


def run_oemer_subprocess(
    image_path: Path,
    job_output_dir: Path,
    use_without_deskew: bool,
    start_time: float,
) -> Dict:
    """Fallback CLI de OEMER."""
    oemer_cmd = resolve_oemer_command()
    cmd = [oemer_cmd, str(image_path.resolve()), "-o", str(job_output_dir)]
    if use_without_deskew:
        cmd.append("--without-deskew")
    print("[OMR] Ejecutando OEMER: %s" % (cmd,), flush=True)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=OEMER_TIMEOUT_SECONDS,
            cwd=str(Path.cwd()),
            shell=False,
            env=_oemer_cpu_env(),
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": "Timeout: OEMER tardó más de 30 minutos",
            "processing_time": time.time() - start_time,
        }

    processing_time = time.time() - start_time
    print("[OMR] OEMER terminó en %.2fs returncode=%s" % (processing_time, result.returncode), flush=True)

    if result.returncode != 0:
        err = (result.stderr or "").strip() or (result.stdout or "").strip()
        if not err:
            err = "OEMER falló sin mensaje (código %d)" % result.returncode
        print("[OMR] stderr: %r stdout: %r" % (result.stderr, result.stdout), file=sys.stderr, flush=True)
        try:
            shutil.rmtree(job_output_dir, ignore_errors=True)
        except OSError:
            pass
        return {"success": False, "error": err, "processing_time": processing_time}

    mxl_path, viz_path = resolve_output_artifacts(job_output_dir, image_path, apply_music21=True)
    success = mxl_path is not None and mxl_path.exists()
    return {
        "success": success,
        "musicxml_path": str(mxl_path.resolve()) if success and mxl_path else None,
        "visualization_path": str(viz_path.resolve()) if viz_path and viz_path.exists() else None,
        "processing_time": processing_time,
        "output": result.stdout,
        "error": None if success else "OEMER no generó MusicXML (subprocess).",
    }


def run_oemer(
    image_path: Path,
    job_output_dir: Path,
    use_without_deskew: bool,
    start_time: float,
) -> Dict:
    """
    Pipeline OEMER: intenta librería; si falla, subprocess CLI.
    Retorna dict con success, musicxml_path, visualization_path, processing_time, error.
    """
    lib_ok, mxl_path, viz_path, lib_err = run_oemer_library(
        image_path, job_output_dir, use_without_deskew
    )
    if lib_ok and mxl_path and mxl_path.exists():
        processing_time = time.time() - start_time
        print("[OMR] OEMER (librería) terminó en %.2fs" % processing_time, flush=True)
        viz_abs = str(viz_path.resolve()) if viz_path and viz_path.exists() else None
        if not viz_abs:
            for p in job_output_dir.glob("*.png"):
                viz_abs = str(p.resolve())
                break
        return {
            "success": True,
            "musicxml_path": str(mxl_path.resolve()),
            "visualization_path": viz_abs,
            "processing_time": processing_time,
            "output": "",
        }

    print("[OMR] Fallback a OEMER por subprocess (%s)" % (lib_err or "librería no usada"), flush=True)
    return run_oemer_subprocess(image_path, job_output_dir, use_without_deskew, start_time)
