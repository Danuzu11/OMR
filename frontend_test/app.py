"""
Interfaz de prueba Streamlit para la API OMR.
Flujo: 1) Subir PDF o imagen → imagen preprocesada. 2) Ver imagen y botón "¿Pasar a OEMER?".
"""
import streamlit as st
import requests
import time
from pathlib import Path

st.set_page_config(page_title="OMR Test", page_icon="🎵", layout="wide")
API_URL = "http://localhost:8000"

st.title("🎵 OMR – Prueba")
st.markdown("Sube un **PDF** o una **imagen** de partitura. Se guardará la imagen preprocesada; luego puedes pasarla a OEMER cuando quieras.")

with st.sidebar:
    st.header("📋 Estado de la API")
    try:
        r = requests.get(f"{API_URL}/", timeout=2)
        if r.status_code == 200:
            st.success("✅ API conectada")
        else:
            st.error("❌ API no responde")
    except Exception:
        st.error("❌ No se puede conectar. ¿API en http://localhost:8000?")

uploaded_file = st.file_uploader(
    "Sube partitura (PDF o imagen)",
    type=["pdf", "png", "jpg", "jpeg", "tiff", "tif"],
    help="PDF: se convierte la primera página a imagen. Imagen: se copia tal cual.",
)

if uploaded_file is not None:
    st.info(f"📄 **{uploaded_file.name}** — {(uploaded_file.size or 0) / 1024:.1f} KB")

    if st.button("📤 Guardar imagen preprocesada", type="primary"):
        with st.spinner("Subiendo y guardando imagen..."):
            try:
                files = {"file": (uploaded_file.name, uploaded_file, uploaded_file.type or "application/octet-stream")}
                resp = requests.post(f"{API_URL}/api/omr/process", files=files, timeout=60)
                if resp.status_code == 200:
                    data = resp.json()
                    jid = data.get("job_id")
                    st.session_state["job_id"] = jid
                    st.session_state["status"] = data.get("status", "image_ready")
                    st.session_state["image_ready"] = True
                    st.session_state["oemer_started"] = False
                    st.success("✅ Imagen preprocesada guardada. Revisa abajo y usa **¿Pasar a OEMER?** cuando quieras.")
                else:
                    st.error("❌ Error: " + (resp.text or str(resp.status_code)))
            except Exception as e:
                st.error("❌ Error: " + str(e))

    job_id = st.session_state.get("job_id")
    if job_id:
        st.markdown("---")
        st.subheader("Paso 1: Imagen preprocesada")
        try:
            img_resp = requests.get(f"{API_URL}/api/omr/preprocessed-image/{job_id}", timeout=10)
            if img_resp.status_code == 200:
                st.image(img_resp.content, caption="Imagen que se enviará a OEMER")
                st.caption("Carpeta: `imagen_preprocesada/<nombre_archivo>_%s`" % job_id)
            else:
                st.warning("No se pudo cargar la imagen (¿job antiguo?). Sube de nuevo.")
        except Exception as e:
            st.warning("No se pudo mostrar la imagen: " + str(e))

        if st.session_state.get("image_ready") and not st.session_state.get("oemer_started"):
            st.markdown("---")
            st.subheader("Paso 2: Pasar a OEMER")
            if st.button("✅ Imagen lista, ¿Pasar imagen a OEMER?", type="primary"):
                try:
                    r = requests.post(f"{API_URL}/api/omr/run-oemer/{job_id}", timeout=10)
                    if r.status_code == 200:
                        st.session_state["oemer_started"] = True
                        st.success("OEMER iniciado. Usa **Consultar estado** para ver el resultado.")
                    else:
                        st.error("Error: " + (r.text or str(r.status_code)))
                except Exception as e:
                    st.error("Error: " + str(e))

        if st.session_state.get("oemer_started"):
            st.markdown("---")
            st.subheader("Estado de OEMER")
            try:
                status_resp = requests.get(f"{API_URL}/api/omr/status/{job_id}", timeout=5)
                if status_resp.status_code != 200:
                    st.warning("No se pudo consultar estado.")
                else:
                    sd = status_resp.json()
                    stat = sd.get("status", "")
                    if stat == "processing":
                        st.warning("🔄 OEMER procesando. Se consulta automáticamente cada 3 minutos.")
                        poll_interval = 180
                        progress = st.progress(0)
                        for i in range(1, poll_interval + 1):
                            time.sleep(1)
                            progress.progress(i / poll_interval)
                        progress.empty()
                        try:
                            st.rerun()
                        except Exception:
                            st.experimental_rerun()
                    elif stat == "completed":
                        st.success("✅ OEMER completado")
                        if sd.get("musicxml_path"):
                            st.download_button(
                                "📥 Descargar MusicXML",
                                data=requests.get(f"{API_URL}/api/omr/download/{job_id}/musicxml").content,
                                file_name="partitura.musicxml",
                                mime="application/xml",
                            )
                        if sd.get("visualization_path"):
                            viz = requests.get(f"{API_URL}/api/omr/download/{job_id}/visualization")
                            if viz.status_code == 200:
                                st.image(viz.content, caption="Análisis")
                        if sd.get("processing_time") is not None:
                            st.info("⏱️ Tiempo: %.1f s" % sd["processing_time"])
                    elif stat == "failed":
                        st.error("❌ OEMER falló")
                        if sd.get("error"):
                            st.error(sd["error"])
                    else:
                        st.info("Estado: %s" % stat)
            except Exception as e:
                st.error("Error al consultar: " + str(e))

st.markdown("---")
st.caption("API en %s | Flujo: subir → ver imagen preprocesada → Pasar a OEMER cuando quieras." % API_URL)
