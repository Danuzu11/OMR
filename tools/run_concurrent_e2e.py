#!/usr/bin/env python3
"""
E2E: envía 2 PDFs a la API OMR en paralelo, hace polling y verifica MusicXML.

Uso:
  python tools/run_concurrent_e2e.py
  python tools/run_concurrent_e2e.py --api-url http://localhost:8000 --poll-interval 30

Requiere la API en ejecución (start_api.py). OEMER suele tardar 3–7 min por job.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TOOLS_DIR = Path(__file__).resolve().parent
SAMPLE_DIR = TOOLS_DIR / "sample_pdfs"
DEFAULT_API = "http://localhost:8000"
TERMINAL = frozenset({"completed", "failed"})


def http_json(
    method: str,
    url: str,
    data: Optional[bytes] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 120,
) -> Tuple[int, Any]:
    req = urllib.request.Request(url, data=data, method=method)
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(body)
            except json.JSONDecodeError:
                return resp.status, body
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(body)
        except json.JSONDecodeError:
            return e.code, body


def wait_for_api(base_url: str, timeout_sec: int = 90) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            code, _ = http_json("GET", base_url.rstrip("/") + "/", timeout=5)
            if code == 200:
                print("[e2e] API disponible:", base_url)
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def upload_pdf(base_url: str, pdf_path: Path) -> str:
    boundary = "----omre2e%d" % int(time.time() * 1000)
    pdf_bytes = pdf_path.read_bytes()
    body = (
        ("--%s\r\n" % boundary).encode()
        + b'Content-Disposition: form-data; name="file"; filename="%s"\r\n' % pdf_path.name.encode()
        + b"Content-Type: application/pdf\r\n\r\n"
        + pdf_bytes
        + b"\r\n--%s--\r\n" % boundary.encode()
    )
    url = base_url.rstrip("/") + "/api/omr/process"
    code, data = http_json(
        "POST",
        url,
        data=body,
        headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary},
        timeout=300,
    )
    if code != 200 or not isinstance(data, dict) or not data.get("job_id"):
        raise RuntimeError("process falló para %s: %s %s" % (pdf_path.name, code, data))
    job_id = data["job_id"]
    print("[e2e] %s → job_id=%s (image_ready)" % (pdf_path.name, job_id))
    return job_id


def start_oemer(base_url: str, job_id: str) -> None:
    url = base_url.rstrip("/") + "/api/omr/run-oemer/%s" % job_id
    payload = json.dumps({"without_deskew": True}).encode()
    code, data = http_json(
        "POST",
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        timeout=60,
    )
    if code != 200:
        raise RuntimeError("run-oemer falló job %s: %s %s" % (job_id, code, data))
    print("[e2e] run-oemer encolado job %s" % job_id)


def poll_until_done(
    base_url: str,
    job_id: str,
    poll_interval: int,
    max_wait_sec: int,
) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/api/omr/status/%s" % job_id
    deadline = time.time() + max_wait_sec
    last_status = "unknown"
    while time.time() < deadline:
        code, data = http_json("GET", url, timeout=30)
        if code != 200 or not isinstance(data, dict):
            print("[e2e] poll error job %s: %s" % (job_id, code))
            time.sleep(poll_interval)
            continue
        last_status = data.get("status", "unknown")
        elapsed = data.get("processing_time")
        err = data.get("error")
        print(
            "[e2e] job %s status=%s%s%s"
            % (
                job_id,
                last_status,
                " (%.0fs)" % elapsed if elapsed else "",
                " error=%s" % err if err else "",
            )
        )
        if last_status in TERMINAL:
            return data
        time.sleep(poll_interval)
    raise TimeoutError("Timeout esperando job %s (último status=%s)" % (job_id, last_status))


def download_musicxml(base_url: str, job_id: str) -> bytes:
    url = base_url.rstrip("/") + "/api/omr/download/%s/musicxml" % job_id
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def run_job_pipeline(
    base_url: str,
    pdf_path: Path,
    poll_interval: int,
    max_wait_sec: int,
) -> Dict[str, Any]:
    job_id = upload_pdf(base_url, pdf_path)
    start_oemer(base_url, job_id)
    result = poll_until_done(base_url, job_id, poll_interval, max_wait_sec)
    outcome: Dict[str, Any] = {
        "pdf": pdf_path.name,
        "job_id": job_id,
        "status": result.get("status"),
        "error": result.get("error"),
        "musicxml_ok": False,
        "musicxml_bytes": 0,
    }
    if result.get("status") == "completed":
        try:
            xml = download_musicxml(base_url, job_id)
            outcome["musicxml_bytes"] = len(xml)
            snippet = xml[:200].decode("utf-8", errors="replace").lower()
            outcome["musicxml_ok"] = len(xml) > 50 and (
                "<?xml" in snippet or "score-partwise" in snippet or "<score" in snippet
            )
            print(
                "[e2e] job %s MusicXML: %d bytes, válido=%s"
                % (job_id, len(xml), outcome["musicxml_ok"])
            )
        except Exception as e:
            outcome["error"] = "download musicxml: %s" % e
    return outcome


def resolve_pdfs(explicit: List[str]) -> List[Path]:
    if explicit:
        paths = [Path(p).resolve() for p in explicit]
        if len(paths) < 2:
            raise SystemExit("Indica al menos 2 PDFs con --pdf")
        return paths[:2]
    if not SAMPLE_DIR.exists():
        SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    found = sorted(SAMPLE_DIR.glob("*.pdf"))
    if len(found) < 2:
        raise SystemExit(
            "Coloca 2 PDFs en tools/sample_pdfs/ o usa --pdf ruta1 --pdf ruta2"
        )
    return found[:2]


def main() -> int:
    parser = argparse.ArgumentParser(description="E2E concurrente OMR (2 PDFs)")
    parser.add_argument("--api-url", default=DEFAULT_API)
    parser.add_argument("--pdf", action="append", default=[], help="Ruta PDF (repetir 2 veces)")
    parser.add_argument("--poll-interval", type=int, default=30, help="Segundos entre polls")
    parser.add_argument("--max-wait-minutes", type=int, default=45)
    parser.add_argument("--wait-api", type=int, default=0, help="Esperar API N segundos antes de empezar")
    args = parser.parse_args()

    if args.wait_api > 0:
        if not wait_for_api(args.api_url, args.wait_api):
            print("[e2e] API no respondió a tiempo", file=sys.stderr)
            return 2

    pdfs = resolve_pdfs(args.pdf)
    max_wait = args.max_wait_minutes * 60
    print("[e2e] Iniciando 2 jobs en paralelo:", [p.name for p in pdfs])
    print("[e2e] poll cada %ds, máximo %d min" % (args.poll_interval, args.max_wait_minutes))

    results: List[Dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            pool.submit(
                run_job_pipeline,
                args.api_url,
                pdf,
                args.poll_interval,
                max_wait,
            ): pdf
            for pdf in pdfs
        }
        for fut in as_completed(futures):
            pdf = futures[fut]
            try:
                results.append(fut.result())
            except Exception as e:
                results.append({"pdf": pdf.name, "status": "error", "error": str(e), "musicxml_ok": False})

    print("\n[e2e] === Resumen ===")
    ok = 0
    for r in sorted(results, key=lambda x: x.get("pdf", "")):
        line = "%s job=%s status=%s xml_ok=%s" % (
            r.get("pdf"),
            r.get("job_id", "-"),
            r.get("status"),
            r.get("musicxml_ok"),
        )
        if r.get("error"):
            line += " err=%s" % r["error"]
        print(line)
        if r.get("status") == "completed" and r.get("musicxml_ok"):
            ok += 1

    if ok == 2:
        print("[e2e] OK — ambos jobs entregaron MusicXML")
        return 0
    print("[e2e] FALLO — %d/2 jobs con XML válido" % ok, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
