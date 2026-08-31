"""
Punto de entrada en desarrollo: fuerza CPU, fija cwd en la raíz OMR.

Uso:
  python start_api.py
  python start_api.py --with-e2e    # arranca API y lanza prueba 2 PDFs en background

Equivale a uvicorn sobre api.main:app con reload.
"""
import argparse
import os
import subprocess
import sys
import threading
import time
import urllib.request

os.environ.setdefault("CUDA_VISIBLE_DEVICES", "")
os.environ.setdefault("ORT_USE_CUDA", "0")

import uvicorn
from pathlib import Path

project_root = Path(__file__).parent
os.chdir(project_root)

# Auto-patch oemer ONNX model for CPU (safe to run every time)
try:
    sys.path.insert(0, str(project_root))
    from patch_onnx_cpu import main as _patch_main
    _patch_main()
except Exception as _patch_err:
    print("[start_api] ONNX patch skipped: %s" % _patch_err)


def _wait_for_api(port: int = 8000, timeout_sec: int = 120) -> bool:
    url = "http://127.0.0.1:%d/" % port
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def _run_e2e_background(port: int) -> None:
    if not _wait_for_api(port):
        print("[start_api] E2E omitido: API no respondió a tiempo", file=sys.stderr)
        return
    script = project_root / "tools" / "run_concurrent_e2e.py"
    if not script.exists():
        print("[start_api] No se encontró %s" % script, file=sys.stderr)
        return
    print("[start_api] Lanzando E2E concurrente (2 PDFs)...")
    subprocess.run(
        [sys.executable, str(script), "--api-url", "http://127.0.0.1:%d" % port, "--poll-interval", "30"],
        cwd=str(project_root),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Arrancar API OMR en desarrollo")
    parser.add_argument(
        "--with-e2e",
        action="store_true",
        help="Tras levantar la API, ejecutar tools/run_concurrent_e2e.py (2 PDFs en sample_pdfs/)",
    )
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.with_e2e:
        t = threading.Thread(target=_run_e2e_background, args=(args.port,), daemon=True)
        t.start()

    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=args.port,
        reload=True,
    )
