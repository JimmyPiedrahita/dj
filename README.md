# 🎧 AI DJ Studio

Este proyecto es un sistema de DJ automatizado impulsado por Inteligencia Artificial. Analiza tu biblioteca musical local, detecta la tonalidad y el ritmo, y genera una sesión de mezcla continua con intervenciones de voz generadas por IA (usando Gemini y Edge TTS).

## 📂 Estructura del Proyecto

- **`analizar.py`**: Escanea la carpeta `songs/`, analiza las características musicales de los archivos (Tonalidad/Key) y genera un archivo `biblioteca.json`.
- **`dj_core.py`**: El núcleo del sistema. Carga la biblioteca, selecciona canciones, genera guiones de presentación con IA, crea la voz del DJ y mezcla el audio en tiempo real o genera archivos de sesión.
- **`songs/`**: Directorio donde debes colocar tus archivos de música (.mp3).

## 🚀 Instalación y Requisitos

### 1. Requisitos Previos

- Python 3.8 o superior.
- **FFmpeg**: Necesario para que `pydub` manipule archivos de audio.
  - *Windows*: Descargar y agregar al PATH.
  - *Linux*: `sudo apt install ffmpeg`
  - *Mac*: `brew install ffmpeg`

### 2. Instalar Dependencias

Ejecuta el siguiente comando para instalar las librerías necesarias:

```bash
pip install librosa numpy tinytag edge-tts pydub pygame python-dotenv google-generativeai gradio_client
```

## ⚙️ Configuración

1. Crea un archivo llamado `.env` en la raíz del proyecto.
2. Agrega tus claves de API necesarias:

```ini
GOOGLE_API_KEY=tu_api_key_de_google_gemini
HF_TOKEN=tu_token_de_hugging_face_si_aplica
```

## ▶️ Uso

### Paso 1: Preparar la música
Coloca tus archivos MP3 en la carpeta `songs/`.

### Paso 2: Analizar la biblioteca
Antes de iniciar el DJ, necesitas analizar tus canciones para que el sistema conozca su tonalidad y metadatos.

```bash
python analizar.py
```
*Esto generará un archivo `biblioteca.json`.*

### Paso 3: Iniciar el DJ
Ejecuta el núcleo del sistema para comenzar la generación de la sesión.

```bash
python dj_core.py
```

## 🛠️ Tecnologías Usadas

- **Google Gemini**: Para la generación creativa de los guiones del DJ.
- **Edge TTS**: Para la síntesis de voz natural.
- **Librosa**: Para el análisis musical (Detección de Key/BPM).
- **Pydub**: Para el procesamiento de audio y mezclas.
