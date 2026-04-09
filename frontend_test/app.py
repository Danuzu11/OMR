"""
Interfaz de prueba Streamlit para la API OMR (solo pruebas; el front real es SolfeusAIStudio).

Navegación: Subir y procesar | Comparar OEMER vs music21.
En Comparar, cada partitura es un par: OEMER puro + music21 corregido (ej. pollitos ↔ pollitos_corrected).
"""
import streamlit as st
import requests
import time

st.set_page_config(page_title="OMR Test", page_icon="🎵", layout="wide")
API_URL = "http://localhost:8000"

# --- Navegación por vistas ---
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

    st.divider()
    vista = st.radio(
        "Vista",
        ["Subir y procesar", "Comparar OEMER vs music21"],
        index=0,
        help="Subir: solo PDF → OEMER. Comparar: reproducir pares raw/corrected por partitura.",
    )

# --- Vista 1: Subir y procesar (solo session: subir → imagen lista → OEMER; sin listar carpetas) ---
if vista == "Subir y procesar":
    st.title("🎵 OMR – Subir y procesar")
    st.markdown("Sube solo **PDF** (primera página). Tras guardar verás la imagen raster y podrás pasar a OEMER. Los XML se guardan en las carpetas al completar.")

    uploaded_file = st.file_uploader(
        "Sube partitura (solo PDF)",
        type=["pdf"],
        help="Solo PDF: se convierte la primera página a imagen para OEMER.",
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
                        st.success("✅ Guardado. Abajo verás la imagen y el botón para pasar a OEMER.")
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
                st.warning("No se pudo cargar la imagen. Sube de nuevo.")
        except Exception as e:
            st.warning("No se pudo mostrar la imagen: " + str(e))

        if st.session_state.get("image_ready") and not st.session_state.get("oemer_started"):
            st.markdown("---")
            st.subheader("Paso 2: Pasar a OEMER")
            sin_deskew = st.checkbox(
                "Forzar sin deskew (recomendado para PDFs limpios)",
                value=True,
                help="Activa --without-deskew en OEMER.",
            )
            if st.button("✅ Imagen lista, ¿Pasar imagen a OEMER?", type="primary"):
                try:
                    r = requests.post(
                        f"{API_URL}/api/omr/run-oemer/{job_id}",
                        json={"without_deskew": sin_deskew},
                        timeout=10,
                    )
                    if r.status_code == 200:
                        st.session_state["oemer_started"] = True
                        st.success("OEMER iniciado. Espera a que termine (se actualiza abajo).")
                        st.rerun()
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
                    st.warning("No se pudo consultar estado (¿API reiniciada?). El job sigue en la API hasta que termine.")
                else:
                    sd = status_resp.json()
                    stat = sd.get("status", "")
                    if stat == "processing":
                        st.warning("🔄 OEMER procesando…")
                        progress = st.progress(0)
                        for i in range(1, 31):
                            time.sleep(1)
                            progress.progress(i / 30)
                        progress.empty()
                        try:
                            st.rerun()
                        except Exception:
                            st.experimental_rerun()
                    elif stat == "completed":
                        st.success("✅ OEMER completado (XML guardados en raw/ y corrected/)")
                        if sd.get("musicxml_path"):
                            st.download_button(
                                "📥 Descargar MusicXML",
                                data=requests.get(f"{API_URL}/api/omr/download/{job_id}/musicxml").content,
                                file_name="partitura.musicxml",
                                mime="application/xml",
                            )
                            st.markdown(f"[▶️ Reproducir]({API_URL}/player?job_id={job_id}) · En **Comparar** verás raw vs corrected.")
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

    st.caption("API en %s" % API_URL)

# --- Vista 2: Comparar OEMER vs music21 (elige desde carpetas) ---
else:
    st.title("🎵 Comparar OEMER puro vs music21")
    st.markdown("Partituras **ya creadas** en `salida_omr/raw/` y `salida_omr/corrected/`. Elige una y reproduce ambos.")

    try:
        list_resp = requests.get(f"{API_URL}/api/omr/list-from-folders", timeout=5)
        if list_resp.status_code != 200:
            st.warning("No se pudo cargar la lista desde carpetas.")
            available = []
        else:
            available = list_resp.json()
    except Exception:
        available = []

    if not available:
        st.info("No hay partituras en las carpetas. Procesa alguna en **Subir y procesar** (los XML se copian a raw/ y corrected/ al completar).")
    else:
        options = ["%s (%s)" % (item.get("name") or item.get("job_id"), item.get("job_id")) for item in available]
        choice = st.selectbox(
            "Elige partitura (desde salida_omr/raw y corrected)",
            range(len(options)),
            format_func=lambda i: options[i],
            key="compare_select",
        )
        if choice is not None and 0 <= choice < len(available):
            item = available[choice]
            job_id = item.get("job_id") or ""
            name = item.get("name") or job_id
            st.subheader("📄 %s" % name)
            col_raw, col_corrected = st.columns(2)
            with col_raw:
                st.markdown("**OEMER puro**")
                st.caption("XML tal como lo devuelve OEMER (sin music21)")
                player_raw_url = "%s/player?job_id=%s&version=raw" % (API_URL, job_id)
                st.components.v1.html(
                    '<iframe src="%s" width="100%%" height="320" frameborder="0" title="Reproductor OEMER puro"></iframe>' % player_raw_url,
                    height=320,
                    scrolling=False,
                )
                try:
                    xml_raw = requests.get(f"{API_URL}/api/omr/compare/raw/{job_id}", timeout=10)
                    if xml_raw.status_code == 200:
                        st.download_button("Descargar XML", data=xml_raw.content, file_name="%s_raw.musicxml" % name, mime="application/xml", key="dl_raw_%s" % job_id)
                    st.markdown("[Descargar MIDI (raw)](%s/api/omr/play/%s/midi?version=raw)" % (API_URL, job_id))
                except Exception as e:
                    st.error(str(e))
            with col_corrected:
                st.markdown("**music21 corregido**")
                st.caption("XML después de music21 (makeNotation)")
                player_corr_url = "%s/player?job_id=%s&version=corrected" % (API_URL, job_id)
                st.components.v1.html(
                    '<iframe src="%s" width="100%%" height="320" frameborder="0" title="Reproductor music21"></iframe>' % player_corr_url,
                    height=320,
                    scrolling=False,
                )
                try:
                    xml_corr = requests.get(f"{API_URL}/api/omr/compare/corrected/{job_id}", timeout=10)
                    if xml_corr.status_code == 200:
                        st.download_button("Descargar XML", data=xml_corr.content, file_name="%s_corrected.musicxml" % name, mime="application/xml", key="dl_corr_%s" % job_id)
                    st.markdown("[Descargar MIDI (corrected)](%s/api/omr/play/%s/midi?version=corrected)" % (API_URL, job_id))
                except Exception as e:
                    st.error(str(e))

    st.caption("Lista desde salida_omr/raw/ y corrected/ (disco) | API en %s" % API_URL)
