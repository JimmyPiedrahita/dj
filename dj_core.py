import json
import random
import os
import time
import asyncio
import warnings
import shutil
import edge_tts
from pydub import AudioSegment
import pygame
from dotenv import load_dotenv
import google.generativeai as genai
from gradio_client import Client

# Configuración inicial
os.environ["GRPC_VERBOSITY"] = "ERROR"
os.environ["GLOG_minloglevel"] = "2"
warnings.filterwarnings("ignore")
load_dotenv()

# Variables
API_KEY_GEMINI = os.getenv("GOOGLE_API_KEY")
HF_TOKEN = os.getenv("HF_TOKEN")

# Configuración Voz
ARCHIVO_REFERENCIA = "referencia.wav"
IDIOMA_CLON = "es"
VOZ_RESPALDO = "es-CO-SalomeNeural"
VELOCIDAD_RESPALDO = "+0%"
TONO_RESPALDO = "+0Hz"

# Archivos
ARCHIVO_BIBLIOTECA = "biblioteca.json"
ARCHIVO_SALIDA = "sesion_live.mp3"
ARCHIVO_ESTADO = "estado_dj.json"
TIEMPO_CROSSFADE = 8000 
TIEMPO_EXPIRACION = 1800 

# Inits
genai.configure(api_key=API_KEY_GEMINI)
pygame.mixer.init()

# Conexión Hugging Face (Corregida)
client_hf = None
print("Conectando con Hugging Face...")
try:
    # Quitamos hf_token del constructor para evitar el error
    client_hf = Client("coqui/xtts") 
    print("HF Conectado.")
except Exception as e:
    print(f"HF no disponible: {e}. Se usará solo respaldo.")

# --- GESTION DE MEMORIA ---
def cargar_estado():
    if not os.path.exists(ARCHIVO_ESTADO): return None
    try:
        with open(ARCHIVO_ESTADO, 'r', encoding='utf-8') as f: return json.load(f)
    except: return None

def guardar_estado(ultima_cancion):
    estado = {
        "ultima_cancion": ultima_cancion['titulo'],
        "ultimo_artista": ultima_cancion['artista'],
        "timestamp": time.time()
    }
    with open(ARCHIVO_ESTADO, 'w', encoding='utf-8') as f: json.dump(estado, f)

# --- MOTOR PRINCIPAL ---
def cargar_biblioteca():
    with open(ARCHIVO_BIBLIOTECA, 'r', encoding='utf-8') as f: return json.load(f)

def seleccionar_bloque_dinamico(datos):
    if len(datos) < 3: return None
    cantidad = random.choices([1, 2, 3], weights=[20, 50, 30], k=1)[0]
    playlist = []
    playlist.append(random.choice(datos))
    
    print(f"\nPlanificando bloque de {cantidad} canciones")
    while len(playlist) < cantidad:
        bpm_objetivo = playlist[-1]['bpm']
        candidatos = [c for c in datos if c not in playlist and (bpm_objetivo * 0.9) <= c['bpm'] <= (bpm_objetivo * 1.1)]
        if candidatos: playlist.append(random.choice(candidatos))
        else:
            restantes = [c for c in datos if c not in playlist]
            if restantes: playlist.append(random.choice(restantes))
            else: break 
    return playlist

def generar_guion_avanzado(playlist, estado_previo):
    print("Generando guion...")
    c1 = playlist[0]
    siguientes = playlist[1:]
    estilos = ["HISTORIA", "ENERGIA", "TECNICO", "MINIMALISTA"]
    estilo_actual = random.choice(estilos)
    
    contexto = ""
    if estado_previo:
        if (time.time() - estado_previo['timestamp']) < 1800 and random.random() > 0.5:
            contexto = f"Veníamos de '{estado_previo['ultima_cancion']}'."

    info_sig = ""
    if len(siguientes) >= 1: info_sig = f"Luego: '{siguientes[0]['titulo']}'."

    prompt = f"""
    Eres 'Livi', DJ. Canción actual: '{c1['titulo']}' de {c1['artista']}. {info_sig}
    Contexto: {contexto}. Estilo: {estilo_actual}.
    REGLAS: Natural, sin saludos repetitivos. Max 30 palabras. Texto plano.
    """
    
    modelos = ['gemma-3-27b-it', 'gemini-1.5-flash']
    for m in modelos:
        try:
            model = genai.GenerativeModel(m)
            response = model.generate_content(prompt)
            if response.text: return response.text.replace("*", "").strip()
        except: continue
    return f"¡Vamos con {c1['titulo']}!"

# --- FUNCION DE VOZ HIBRIDA ---
async def generar_audio_inteligente(texto, salida="voz_dj.mp3"):
    
    # 1. Intento HF (Clonación)
    if client_hf and os.path.exists(ARCHIVO_REFERENCIA):
        print("Intentando clonar voz (HF)...")
        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, lambda: client_hf.predict(
                prompt=texto,
                language=IDIOMA_CLON,
                audio_file_pth=ARCHIVO_REFERENCIA,
                mic_file_path=None,
                use_mic=False,
                voice_cleanup=False,
                no_lang_auto_detect=False,
                agree=True,
                api_name="/predict"
            ))
            shutil.move(result[1], salida)
            return salida
        except Exception as e:
            print(f"Fallo HF ({e}). Pasando a respaldo...")

    # 2. Respaldo Edge-TTS
    print("Generando voz respaldo (Salome)...")
    try:
        comunicate = edge_tts.Communicate(text=texto, voice=VOZ_RESPALDO, rate=VELOCIDAD_RESPALDO, pitch=TONO_RESPALDO)
        await comunicate.save(salida)
        return salida
    except Exception as e:
        print(f"Error voz: {e}")
        return None

def crear_sesion_mix(ruta_voz, playlist):
    print("Mezclando...")
    try:
        voz = AudioSegment.from_file(ruta_voz) + 2
        mix = AudioSegment.from_file(playlist[0]['ruta'])
        
        dur = len(voz)
        if dur > len(mix): dur = len(mix) - 2000

        intro = mix[:dur + 1500] - 12
        resto = mix[dur + 1500:]
        
        mix = intro.overlay(voz, position=0).append(resto, crossfade=800)
        
        if len(playlist) > 1:
            for i in range(1, len(playlist)):
                sig = AudioSegment.from_file(playlist[i]['ruta'])
                mix = mix.append(sig, crossfade=8000)

        mix.export(ARCHIVO_SALIDA, format="mp3")
        if os.path.exists(ruta_voz): os.remove(ruta_voz)
        print(f"Listo: {ARCHIVO_SALIDA}")
    except Exception as e:
        print(f"Error mezcla: {e}")

def reproducir(archivo):
    print("AL AIRE...")
    if not os.path.exists(archivo): return
    pygame.mixer.music.load(archivo)
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy():
        time.sleep(1) 
    pygame.mixer.music.unload() 

def main():
    print("DJ LIVI - SISTEMA HIBRIDO")
    biblioteca = cargar_biblioteca()
    if not biblioteca: return
    
    while True:
        try:
            estado = cargar_estado()
            playlist = seleccionar_bloque_dinamico(biblioteca)
            if not playlist: break

            print("Playlist:")
            for c in playlist: print(f"- {c['titulo']}")

            guion = generar_guion_avanzado(playlist, estado)
            print(f"Livi: {guion}")
            
            archivo_voz = asyncio.run(generar_audio_inteligente(guion))
            
            if archivo_voz:
                crear_sesion_mix(archivo_voz, playlist)
                guardar_estado(playlist[-1])
                reproducir(ARCHIVO_SALIDA)
            else:
                reproducir(playlist[0]['ruta'])
            
            print("\nSiguiente bloque...\n")
            
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"Error: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()