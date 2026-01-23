"""
Interfaz de prueba Streamlit para la API OMR
"""
import streamlit as st
import requests
import time
from pathlib import Path
import json

# Configuración de la página
st.set_page_config(
    page_title="OMR Test Interface",
    page_icon="🎵",
    layout="wide"
)

# URL de la API (ajusta si es necesario)
API_URL = "http://localhost:8000"

st.title("🎵 Interfaz de Prueba OMR")
st.markdown("Sube una partitura (PDF o imagen) para procesarla con OEMER")

# Sidebar con opciones
with st.sidebar:
    st.header("⚙️ Opciones de Procesamiento")
    use_tensorflow = st.checkbox("Usar TensorFlow", value=False)
    save_cache = st.checkbox("Guardar Cache", value=False)
    deskew = st.checkbox("Corrección de Inclinación", value=True)
    
    st.markdown("---")
    st.markdown("### 📋 Estado de la API")
    
    # Verificar conexión con API
    try:
        response = requests.get(f"{API_URL}/", timeout=2)
        if response.status_code == 200:
            st.success("✅ API Conectada")
        else:
            st.error("❌ API no responde correctamente")
    except:
        st.error("❌ No se puede conectar a la API")
        st.info("Asegúrate de que la API esté corriendo en http://localhost:8000")

# Sección principal
uploaded_file = st.file_uploader(
    "Sube una partitura",
    type=["pdf", "png", "jpg", "jpeg", "tiff", "tif"],
    help="Formatos soportados: PDF, PNG, JPG, TIFF"
)

if uploaded_file is not None:
    # Mostrar información del archivo
    col1, col2 = st.columns(2)
    with col1:
        st.info(f"📄 Archivo: {uploaded_file.name}")
        st.info(f"📦 Tamaño: {uploaded_file.size / 1024:.2f} KB")
    
    # Botón para procesar
    if st.button("🚀 Procesar Partitura", type="primary"):
        with st.spinner("Subiendo archivo y iniciando procesamiento..."):
            try:
                # Preparar archivo para envío
                files = {"file": (uploaded_file.name, uploaded_file, uploaded_file.type)}
                data = {
                    "use_tensorflow": use_tensorflow,
                    "save_cache": save_cache,
                    "deskew": deskew
                }
                
                # Enviar a la API
                response = requests.post(
                    f"{API_URL}/api/omr/process",
                    files=files,
                    data=data,
                    timeout=30
                )
                
                if response.status_code == 200:
                    result = response.json()
                    job_id = result["job_id"]
                    
                    st.success(f"✅ Procesamiento iniciado! Job ID: {job_id}")
                    st.session_state["job_id"] = job_id
                    st.session_state["processing"] = True
                else:
                    st.error(f"❌ Error: {response.text}")
                    
            except Exception as e:
                st.error(f"❌ Error al comunicarse con la API: {str(e)}")
    
    # Si hay un job en proceso, mostrar estado
    if "job_id" in st.session_state and st.session_state.get("processing"):
        job_id = st.session_state["job_id"]
        
        st.markdown("---")
        st.subheader("📊 Estado del Procesamiento")
        
        # Placeholder para estado
        status_placeholder = st.empty()
        progress_placeholder = st.empty()
        
        # Polling del estado
        max_attempts = 300  # 5 minutos máximo (1 segundo por intento)
        attempt = 0
        
        while attempt < max_attempts:
            try:
                response = requests.get(f"{API_URL}/api/omr/status/{job_id}")
                
                if response.status_code == 200:
                    status_data = response.json()
                    status = status_data["status"]
                    
                    # Mostrar estado
                    if status == "pending":
                        status_placeholder.info("⏳ Esperando en cola...")
                        progress_placeholder.progress(0.1)
                    elif status == "processing":
                        status_placeholder.warning("🔄 Procesando con OEMER... (esto puede tardar 3-5 minutos)")
                        progress_placeholder.progress(0.5)
                    elif status == "completed":
                        status_placeholder.success("✅ Procesamiento completado!")
                        progress_placeholder.progress(1.0)
                        st.session_state["processing"] = False
                        
                        # Mostrar resultados
                        st.markdown("---")
                        st.subheader("📄 Resultados")
                        
                        col1, col2 = st.columns(2)
                        
                        with col1:
                            if status_data.get("musicxml_path"):
                                st.success("✅ MusicXML generado")
                                st.code(status_data["musicxml_path"], language="text")
                                
                                # Botón para descargar
                                musicxml_url = f"{API_URL}/api/omr/download/{job_id}/musicxml"
                                st.download_button(
                                    "📥 Descargar MusicXML",
                                    data=requests.get(musicxml_url).content,
                                    file_name="partitura.musicxml",
                                    mime="application/xml"
                                )
                        
                        with col2:
                            if status_data.get("visualization_path"):
                                st.success("✅ Visualización generada")
                                st.code(status_data["visualization_path"], language="text")
                                
                                # Mostrar imagen
                                viz_url = f"{API_URL}/api/omr/download/{job_id}/visualization"
                                viz_response = requests.get(viz_url)
                                if viz_response.status_code == 200:
                                    st.image(viz_response.content, caption="Análisis de la partitura")
                                
                                # Botón para descargar
                                st.download_button(
                                    "📥 Descargar Visualización",
                                    data=viz_response.content,
                                    file_name="visualizacion.png",
                                    mime="image/png"
                                )
                        
                        # Mostrar tiempo de procesamiento
                        if status_data.get("processing_time"):
                            st.info(f"⏱️ Tiempo de procesamiento: {status_data['processing_time']:.2f} segundos")
                        
                        # Mostrar contenido del MusicXML
                        if st.checkbox("Mostrar contenido MusicXML"):
                            result_response = requests.get(f"{API_URL}/api/omr/result/{job_id}")
                            if result_response.status_code == 200:
                                result_data = result_response.json()
                                if "musicxml_content" in result_data:
                                    st.code(result_data["musicxml_content"], language="xml")
                        
                        break
                    elif status == "failed":
                        status_placeholder.error("❌ Procesamiento falló")
                        progress_placeholder.progress(0.0)
                        st.session_state["processing"] = False
                        
                        if status_data.get("error"):
                            st.error(f"Error: {status_data['error']}")
                        
                        break
                
                time.sleep(2)  # Esperar 2 segundos antes del siguiente check
                attempt += 1
                
            except Exception as e:
                status_placeholder.error(f"❌ Error al verificar estado: {str(e)}")
                break
        
        if attempt >= max_attempts:
            status_placeholder.error("⏱️ Timeout: El procesamiento está tardando más de lo esperado")

# Footer
st.markdown("---")
st.markdown("### 📚 Información")
st.info("""
Esta es una interfaz de prueba para la API OMR.
- La API debe estar corriendo en http://localhost:8000
- El procesamiento puede tardar 3-5 minutos (con GPU) o más (con CPU)
- En la primera ejecución, OEMER descargará los modelos automáticamente
""")

