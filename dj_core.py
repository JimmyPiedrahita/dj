import json
import random
import os
import time
import asyncio
import google.generativeai as genai
import edge_tts
from pydub import AudioSegment

# --- CONFIGURACION ---
API_KEY_GEMINI = os.getenv("GOOGLE_API_KEY") 
VOZ_DJ = "es-CO-SalomeNeural" 
VELOCIDAD = "+30%" 
TONO = "+2Hz"       

ARCHIVO_BIBLIOTECA = "biblioteca.json"
ARCHIVO_SALIDA = "sesion_completa.mp3"
ARCHIVO_ESTADO = "estado_dj.json" # La memoria de Livi

TIEMPO_CROSSFADE = 10000 
TIEMPO_EXPIRACION = 1800 # 30 minutos (1800 segundos) para considerar nueva sesion

genai.configure(api_key=API_KEY_GEMINI)

# --- GESTION DE MEMORIA ---
def cargar_estado():
    if not os.path.exists(ARCHIVO_ESTADO):
        return None
    try:
        with open(ARCHIVO_ESTADO, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return None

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

def seleccionar_playlist_inteligente(datos):
    if len(datos) < 2: return None
    
    # 1. Elegir C1 (Intentamos no repetir la del estado anterior si es posible)
    c1 = random.choice(datos)
    
    # 2. Buscar C2 compatible en BPM (+/- 10%)
    bpm_objetivo = c1['bpm']
    candidatos = [c for c in datos if c['ruta'] != c1['ruta'] and 
                  (bpm_objetivo * 0.9) <= c['bpm'] <= (bpm_objetivo * 1.1)]
    
    if candidatos:
        c2 = random.choice(candidatos)
        print(f"Match BPM: {c1['bpm']} -> {c2['bpm']}")
    else:
        # Fallback: elegir cualquiera si no hay compatible
        print("No match BPM, eligiendo al azar...")
        c2 = random.choice([c for c in datos if c['ruta'] != c1['ruta']])
        
    return [c1, c2]

def generar_guion(cancion1, cancion2, estado_previo):
    print("Livi pensando guion con contexto...")
    
    # Determinamos si es una sesion nueva o continuacion
    es_continuacion = False
    contexto_txt = ""
    
    if estado_previo:
        tiempo_pasado = time.time() - estado_previo['timestamp']
        if tiempo_pasado < TIEMPO_EXPIRACION:
            es_continuacion = True
            contexto_txt = f"Acaba de sonar '{estado_previo['ultima_cancion']}' de {estado_previo['ultimo_artista']}."
    
    # Construimos el prompt segun el contexto
    if es_continuacion:
        instruccion = f"""
        CONTEXTO: Estamos en medio de una sesion. {contexto_txt}
        AHORA SUENA: 1. '{cancion1['titulo']}' de {cancion1['artista']}.
        DESPUES: 2. '{cancion2['titulo']}' de {cancion2['artista']}.
        
        OBJETIVO: Haz una transicion fluida. NO saludes (ya saludaste antes). 
        Di algo como: "Ese fue [Artista Anterior], y ahora seguimos fluyendo con..."
        Maximo 25 palabras.
        """
    else:
        instruccion = f"""
        CONTEXTO: Estas INICIANDO tu programa de radio ahora mismo.
        PRIMERA CANCION: 1. '{cancion1['titulo']}' de {cancion1['artista']}.
        SEGUNDA CANCION: 2. '{cancion2['titulo']}' de {cancion2['artista']}.
        
        OBJETIVO: Da una bienvenida enérgica a los oyentes ("¡Bienvenidos a su radio personal!"). 
        Presenta la primera canción con emoción.
        Maximo 30 palabras.
        """

    prompt = f"""
    Eres 'Livi', DJ profesional.
    {instruccion}
    Solo dame el texto para leer. Sin emojis ni acotaciones.
    """
    
    model = genai.GenerativeModel('gemma-3-27b-it') 
    response = model.generate_content(prompt)
    return response.text.replace("*", "").strip()

async def generar_audio_tts(texto, salida="voz_dj.mp3"):
    print(f"Generando voz...")
    comunicate = edge_tts.Communicate(text=texto, voice=VOZ_DJ, rate=VELOCIDAD, pitch=TONO)
    await comunicate.save(salida)
    return salida

def crear_sesion_mix(ruta_voz, ruta_c1, ruta_c2):
    print("Mezclando canciones...")
    try:
        voz = AudioSegment.from_mp3(ruta_voz)
        c1 = AudioSegment.from_file(ruta_c1)
        c2 = AudioSegment.from_file(ruta_c2)

        # Ducking Intro
        voz = voz + 2
        duracion_voz = len(voz)
        c1_inicio = c1[:duracion_voz + 2000] - 10
        c1_resto = c1[duracion_voz + 2000:]
        
        intro_mezclada = c1_inicio.overlay(voz, position=0)
        c1_completa = intro_mezclada.append(c1_resto, crossfade=1000)

        # Crossfade Final
        sesion_final = c1_completa.append(c2, crossfade=TIEMPO_CROSSFADE)
        
        sesion_final.export(ARCHIVO_SALIDA, format="mp3")
        print(f"Sesion lista: {ARCHIVO_SALIDA}")
        
        if os.path.exists(ruta_voz): os.remove(ruta_voz)
            
    except Exception as e:
        print(f"Error mezcla: {e}")

def main():
    # 1. Cargar Memoria
    estado = cargar_estado()
    
    biblioteca = cargar_biblioteca()
    bloque = seleccionar_playlist_inteligente(biblioteca)
    
    if not bloque: 
        print("Faltan canciones.")
        return

    c1 = bloque[0]
    c2 = bloque[1]
    
    try:
        # 2. Guion con Contexto
        guion = generar_guion(c1, c2, estado)
        print(f"Livi dice: {guion}")
        
        # 3. Audio y Mezcla
        archivo_voz = asyncio.run(generar_audio_tts(guion))
        crear_sesion_mix(archivo_voz, c1['ruta'], c2['ruta'])
        
        # 4. Guardar Memoria (Recordamos la C2 porque es la ultima del bloque)
        guardar_estado(c2)
        
        # 5. Play
        os.startfile(ARCHIVO_SALIDA)
        
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    main()