import json
import random
import os
import time
import asyncio
import google.generativeai as genai
import edge_tts
from pydub import AudioSegment
import pygame
from dotenv import load_dotenv

load_dotenv()

# --- CONFIGURACION ---
API_KEY_GEMINI = os.getenv("GOOGLE_API_KEY") 
VOZ_DJ = "es-CO-SalomeNeural" 
VELOCIDAD = "+30%" 
TONO = "+10Hz"       

ARCHIVO_BIBLIOTECA = "biblioteca.json"
ARCHIVO_SALIDA = "sesion_live.mp3" # Nombre fijo para el archivo temporal
ARCHIVO_ESTADO = "estado_dj.json"

TIEMPO_CROSSFADE = 8000 
TIEMPO_EXPIRACION = 1800 

genai.configure(api_key=API_KEY_GEMINI)

# Inicializar el mixer de Pygame una sola vez
pygame.mixer.init()

# --- GESTION DE MEMORIA ---
def cargar_estado():
    if not os.path.exists(ARCHIVO_ESTADO): return None
    try:
        with open(ARCHIVO_ESTADO, 'r', encoding='utf-8') as f:
            return json.load(f)
    except: return None

def guardar_estado(ultima_cancion):
    estado = {
        "ultima_cancion": ultima_cancion['titulo'],
        "ultimo_artista": ultima_cancion['artista'],
        "timestamp": time.time()
    }
    with open(ARCHIVO_ESTADO, 'w', encoding='utf-8') as f:
        json.dump(estado, f)

# --- MOTOR PRINCIPAL ---
def cargar_biblioteca():
    with open(ARCHIVO_BIBLIOTECA, 'r', encoding='utf-8') as f:
        return json.load(f)

def seleccionar_bloque_dinamico(datos):
    if len(datos) < 3: return None
    
    cantidad = random.choices([1, 2, 3], weights=[20, 50, 30], k=1)[0]
    playlist = []
    
    # Intenta no repetir la ultima si es posible (simple check)
    c_actual = random.choice(datos)
    playlist.append(c_actual)
    
    print(f"\n--- Planificando bloque de {cantidad} canciones ---")
    
    while len(playlist) < cantidad:
        bpm_objetivo = playlist[-1]['bpm']
        candidatos = [c for c in datos 
                      if c not in playlist and 
                      (bpm_objetivo * 0.9) <= c['bpm'] <= (bpm_objetivo * 1.1)]
        
        if candidatos:
            playlist.append(random.choice(candidatos))
        else:
            restantes = [c for c in datos if c not in playlist]
            if restantes:
                playlist.append(random.choice(restantes))
            else:
                break 
                
    return playlist

def generar_guion_avanzado(playlist, estado_previo):
    print("Livi definiendo estilo y contenido...")
    c1 = playlist[0]
    siguientes = playlist[1:]
    
    estilos = ["HISTORIA", "ENERGIA", "TECNICO", "MINIMALISTA"]
    estilo_actual = random.choice(estilos)
    
    mencionar_anterior = False
    contexto_txt = ""
    
    if estado_previo:
        tiempo_pasado = time.time() - estado_previo['timestamp']
        if tiempo_pasado < TIEMPO_EXPIRACION and random.random() > 0.5:
            mencionar_anterior = True
            contexto_txt = f"Veníamos de escuchar '{estado_previo['ultima_cancion']}'."

    info_siguientes = ""
    if len(siguientes) == 1:
        info_siguientes = f"Y despues pegadito suena '{siguientes[0]['titulo']}'."
    elif len(siguientes) > 1:
        info_siguientes = f"Tengo preparado un bloque de {len(playlist)} canciones. Mas adelante sonará {siguientes[0]['artista']}."

    instrucciones_estilo = ""
    if estilo_actual == "HISTORIA":
        instrucciones_estilo = "Menciona un dato curioso random sobre el artista, el año de la canción o el género."
    elif estilo_actual == "ENERGIA":
        instrucciones_estilo = "Enfócate puramente en subir el ánimo. Usa palabras como 'fuego', 'romper', 'subir'."
    elif estilo_actual == "TECNICO":
        instrucciones_estilo = f"Haz referencia al ritmo o al género ({c1['genero']}). Di que la mezcla viene perfecta."
    elif estilo_actual == "MINIMALISTA":
        instrucciones_estilo = "Sé extremadamente breve. Menos de 15 palabras."

    prompt = f"""
    Eres 'Livi', DJ profesional.
    SITUACION: '{c1['titulo']}' de {c1['artista']} (Género: {c1['genero']}).
    {info_siguientes}
    Contexto previo: {contexto_txt}
    ESTILO: {estilo_actual}.
    INSTRUCCION: {instrucciones_estilo}
    REGLAS: Natural, sin saludos repetitivos. Max 35 palabras. Texto plano.
    """
    
    model = genai.GenerativeModel('gemma-3-27b-it') 
    response = model.generate_content(prompt)
    return response.text.replace("*", "").strip()

async def generar_audio_tts(texto, salida="voz_dj.mp3"):
    print(f"Generando voz...")
    comunicate = edge_tts.Communicate(text=texto, voice=VOZ_DJ, rate=VELOCIDAD, pitch=TONO)
    await comunicate.save(salida)
    return salida

def crear_sesion_mix(ruta_voz, playlist):
    print(f"Mezclando audio...")
    try:
        voz = AudioSegment.from_mp3(ruta_voz)
        voz = voz + 2 
        
        mix_total = AudioSegment.from_file(playlist[0]['ruta'])
        
        # Ducking Intro
        duracion_voz = len(voz)
        intro_c1 = mix_total[:duracion_voz + 1500] - 12
        resto_c1 = mix_total[duracion_voz + 1500:]
        
        mix_total = intro_c1.overlay(voz, position=0).append(resto_c1, crossfade=800)
        
        # Loop Crossfade
        if len(playlist) > 1:
            for i in range(1, len(playlist)):
                cancion_siguiente = AudioSegment.from_file(playlist[i]['ruta'])
                mix_total = mix_total.append(cancion_siguiente, crossfade=TIEMPO_CROSSFADE)

        mix_total.export(ARCHIVO_SALIDA, format="mp3")
        print(f"Bloque listo: {ARCHIVO_SALIDA}")
        
        if os.path.exists(ruta_voz): os.remove(ruta_voz)
            
    except Exception as e:
        print(f"Error mezcla: {e}")

# --- NUEVA FUNCION DE REPRODUCCION ---
def reproducir_bloque_y_esperar(archivo):
    print("🔴 AL AIRE - Reproduciendo bloque...")
    
    # Cargar y reproducir
    pygame.mixer.music.load(archivo)
    pygame.mixer.music.play()
    
    # Bucle de espera: Mientras la musica suene, el codigo espera aqui
    while pygame.mixer.music.get_busy():
        time.sleep(1) # Revisa cada 1 segundo si sigue sonando
        
    print("⏹️ Bloque finalizado.")
    # Descargar el archivo del mixer para poder sobreescribirlo luego
    pygame.mixer.music.unload() 

def main():
    print("📻 INICIANDO SISTEMA DJ LIVI - ON AIR 📻")
    print("Presiona Ctrl+C en la terminal para detener la radio.")
    
    biblioteca = cargar_biblioteca()
    
    # --- BUCLE INFINITO (RADIO MODE) ---
    while True:
        try:
            estado = cargar_estado()
            
            # 1. Planificar
            playlist = seleccionar_bloque_dinamico(biblioteca)
            if not playlist: break

            print("Playlist:")
            for c in playlist: print(f" - {c['titulo']}")

            # 2. Producir (Gemini + TTS + Mix)
            guion = generar_guion_avanzado(playlist, estado)
            print(f"Livi: {guion}")
            
            archivo_voz = asyncio.run(generar_audio_tts(guion))
            crear_sesion_mix(archivo_voz, playlist)
            
            # 3. Guardar estado
            guardar_estado(playlist[-1])
            
            # 4. REPRODUCIR (Esto detiene el codigo hasta que acabe la musica)
            reproducir_bloque_y_esperar(ARCHIVO_SALIDA)
            
            print("\n--- Generando siguiente bloque (Espacio Publicitario/Procesamiento) ---\n")
            # Aqui hay un pequeño silencio mientras se crea el siguiente bloque
            
        except KeyboardInterrupt:
            print("\nApagando radio...")
            break
        except Exception as e:
            print(f"Error en el ciclo: {e}")
            time.sleep(5) # Esperar un poco antes de reintentar si falla

if __name__ == "__main__":
    main()