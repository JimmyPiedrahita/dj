import os
import json
import librosa
import numpy as np
from tinytag import TinyTag
import warnings

# Ignorar advertencias técnicas de librosa para mantener la consola limpia
warnings.filterwarnings('ignore')

# --- CONFIGURACIÓN ---
CARPETA_MUSICA = "./songs"  # La carpeta donde pondrás tus MP3
ARCHIVO_SALIDA = "biblioteca.json"

# --- LA CIENCIA (Detectar Tonalidad) ---
def estimar_tonalidad(y, sr):
    """
    Intenta adivinar la nota musical (Key) analizando la energía cromática.
    Usa el algoritmo de perfiles Krumhansl-Schmuckler.
    """
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    
    # Perfiles de energía para Acordes Mayores y Menores
    major_profile = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
    minor_profile = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
    
    chroma_vals = np.sum(chroma, axis=1)
    max_score = -1
    best_key = "Desconocido"
    notas = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    
    for i in range(12):
        # Compara con perfil Mayor
        score_major = np.corrcoef(chroma_vals, np.roll(major_profile, i))[0, 1]
        if score_major > max_score:
            max_score = score_major
            best_key = f"{notas[i]} Major"
            
        # Compara con perfil Menor
        score_minor = np.corrcoef(chroma_vals, np.roll(minor_profile, i))[0, 1]
        if score_minor > max_score:
            max_score = score_minor
            best_key = f"{notas[i]} Minor"
            
    return best_key

# --- PROCESO PRINCIPAL ---
def analizar_biblioteca():
    datos_canciones = []
    
    if not os.path.exists(CARPETA_MUSICA):
        os.makedirs(CARPETA_MUSICA)
        print(f"❌ La carpeta '{CARPETA_MUSICA}' no existía. La he creado por ti.")
        print("👉 POR FAVOR: Mete algunas canciones MP3 dentro de esa carpeta y vuelve a ejecutarme.")
        return

    archivos = [f for f in os.listdir(CARPETA_MUSICA) if f.lower().endswith(('.mp3', '.flac', '.wav'))]
    total = len(archivos)
    
    if total == 0:
        print(f"⚠️ La carpeta '{CARPETA_MUSICA}' está vacía. Pon música ahí primero.")
        return
    
    print(f"🎧 Iniciando análisis de {total} canciones...")
    print("=" * 60)

    for i, archivo in enumerate(archivos):
        ruta_completa = os.path.join(CARPETA_MUSICA, archivo)
        
        try:
            print(f"⏳ [{i+1}/{total}] Escuchando: {archivo}...", end="\r")
            
            # 1. Metadatos (Texto)
            tag = TinyTag.get(ruta_completa)
            
            # 2. Análisis de Audio (Cargamos 60 segundos desde el segundo 30 para evitar intros silenciosas)
            y, sr = librosa.load(ruta_completa, offset=30, duration=60)
            
            # Detectar BPM
            tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
            # Extraer el valor si es un arreglo de numpy
            if isinstance(tempo, np.ndarray):
                tempo = tempo.item() if tempo.size == 1 else tempo[0]
            bpm = round(float(tempo))
            
            # Detectar Key
            key = estimar_tonalidad(y, sr)
            
            cancion = {
                "archivo": archivo,
                "ruta": ruta_completa,
                "titulo": tag.title or archivo,
                "artista": tag.artist or "Desconocido",
                "genero": tag.genre or "General",
                "bpm": bpm,
                "key": key
            }
            
            datos_canciones.append(cancion)
            print(f"✅ {archivo[:15]}... -> BPM: {bpm} | Key: {key}          ")
            
        except Exception as e:
            print(f"\n❌ Error con {archivo}: {e}")

    # Guardar Base de Datos
    with open(ARCHIVO_SALIDA, 'w', encoding='utf-8') as f:
        json.dump(datos_canciones, f, indent=4, ensure_ascii=False)
        
    print("=" * 60)
    print(f"✨ ¡Listo! Base de datos guardada en '{ARCHIVO_SALIDA}'")

if __name__ == "__main__":
    analizar_biblioteca()