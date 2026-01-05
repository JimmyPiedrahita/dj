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
TONO = "-2Hz"       

ARCHIVO_BIBLIOTECA = "biblioteca.json"
ARCHIVO_SALIDA = "sesion_completa.mp3"
ARCHIVO_ESTADO = "estado_dj.json"

TIEMPO_CROSSFADE = 8000 # 8 segundos es mas estandar para radio
TIEMPO_EXPIRACION = 1800 

genai.configure(api_key=API_KEY_GEMINI)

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

# NUEVA FUNCION: Selecciona 1, 2 o 3 canciones
def seleccionar_bloque_dinamico(datos):
    if len(datos) < 3: return None
    
    # 1. Decidir cuantas canciones sonaran (1, 2 o 3)
    # Pesos: 20% de probabilidad de 1 cancion, 50% de 2, 30% de 3
    cantidad = random.choices([1, 2, 3], weights=[20, 50, 30], k=1)[0]
    
    playlist = []
    
    # 2. Elegir la primera
    c_actual = random.choice(datos)
    playlist.append(c_actual)
    
    print(f"Planificando bloque de {cantidad} canciones...")
    
    # 3. Elegir las siguientes basadas en BPM (Cadena)
    while len(playlist) < cantidad:
        bpm_objetivo = playlist[-1]['bpm'] # BPM de la ultima agregada
        
        # Buscamos candidatos compatibles (+/- 10%) que no esten ya en la playlist
        candidatos = [c for c in datos 
                      if c not in playlist and 
                      (bpm_objetivo * 0.9) <= c['bpm'] <= (bpm_objetivo * 1.1)]
        
        if candidatos:
            siguiente = random.choice(candidatos)
            playlist.append(siguiente)
        else:
            # Fallback si no hay match, elegimos cualquiera que no este repetida
            restantes = [c for c in datos if c not in playlist]
            if restantes:
                playlist.append(random.choice(restantes))
            else:
                break # No hay mas canciones disponibles
                
    return playlist

def generar_guion_avanzado(playlist, estado_previo):
    print("Livi definiendo estilo y contenido...")
    
    c1 = playlist[0]
    siguientes = playlist[1:]
    
    # --- LOGICA DEL DIRECTOR (Estilos) ---
    estilos = ["HISTORIA", "ENERGIA", "TECNICO", "MINIMALISTA"]
    estilo_actual = random.choice(estilos)
    
    # Decidir si mencionamos lo anterior (Solo 50% de las veces para variar)
    mencionar_anterior = False
    contexto_txt = ""
    
    if estado_previo:
        tiempo_pasado = time.time() - estado_previo['timestamp']
        if tiempo_pasado < TIEMPO_EXPIRACION and random.random() > 0.5:
            mencionar_anterior = True
            contexto_txt = f"Veníamos de escuchar '{estado_previo['ultima_cancion']}'."

    # Construccion de info de las siguientes canciones
    info_siguientes = ""
    if len(siguientes) == 1:
        info_siguientes = f"Y despues pegadito suena '{siguientes[0]['titulo']}'."
    elif len(siguientes) > 1:
        info_siguientes = f"Tengo preparado un bloque de {len(playlist)} canciones. Mas adelante sonará {siguientes[0]['artista']}."

    # Prompt Dinamico
    instrucciones_estilo = ""
    if estilo_actual == "HISTORIA":
        instrucciones_estilo = "Menciona un dato curioso random sobre el artista, el año de la canción o el género. Que suene culto pero cool."
    elif estilo_actual == "ENERGIA":
        instrucciones_estilo = "Enfócate puramente en subir el ánimo. Usa palabras como 'fuego', 'romper', 'subir'."
    elif estilo_actual == "TECNICO":
        instrucciones_estilo = f"Haz referencia al ritmo o al género ({c1['genero']}). Di que la mezcla viene perfecta."
    elif estilo_actual == "MINIMALISTA":
        instrucciones_estilo = "Sé extremadamente breve. Menos de 15 palabras. Directo a la música."

    prompt = f"""
    Eres 'Livi', DJ profesional.
    
    SITUACION ACTUAL:
    - Canción que va a sonar YA: '{c1['titulo']}' de {c1['artista']} (Género: {c1['genero']}).
    - {info_siguientes}
    - Contexto previo: {contexto_txt}
    
    TU ESTILO PARA ESTA INTERVENCION: {estilo_actual}.
    INSTRUCCION: {instrucciones_estilo}
    
    REGLAS:
    1. Si el estilo no es minimalista, sé natural, usa jerga latina suave.
    2. NO saludes si hay contexto previo. Si no hay contexto, un saludo rapido.
    3. NO menciones siempre la canción anterior, solo si el contexto lo dice.
    4. Longitud maxima: 35 palabras.
    
    Solo dame el texto plano para el TTS.
    """
    
    # Usamos flash por rapidez y estabilidad
    model = genai.GenerativeModel('gemma-3-27b-it') 
    response = model.generate_content(prompt)
    return response.text.replace("*", "").strip()

async def generar_audio_tts(texto, salida="voz_dj.mp3"):
    print(f"Generando voz...")
    comunicate = edge_tts.Communicate(text=texto, voice=VOZ_DJ, rate=VELOCIDAD, pitch=TONO)
    await comunicate.save(salida)
    return salida

# MEZCLADOR MULTI-PISTA
def crear_sesion_mix(ruta_voz, playlist):
    print(f"Mezclando bloque de {len(playlist)} canciones...")
    try:
        # 1. Preparar Intro (Voz + Primera Cancion)
        voz = AudioSegment.from_mp3(ruta_voz)
        voz = voz + 2 # Subir volumen voz
        
        mix_total = AudioSegment.from_file(playlist[0]['ruta'])
        
        # Ducking para la primera cancion
        duracion_voz = len(voz)
        intro_c1 = mix_total[:duracion_voz + 1500] - 12 # Bajar volumen
        resto_c1 = mix_total[duracion_voz + 1500:]
        
        # Pegar voz
        mix_total = intro_c1.overlay(voz, position=0).append(resto_c1, crossfade=800)
        
        # 2. Loop para agregar el resto de canciones con Crossfade
        if len(playlist) > 1:
            for i in range(1, len(playlist)):
                cancion_siguiente = AudioSegment.from_file(playlist[i]['ruta'])
                print(f" -> Pegando: {playlist[i]['titulo']}...")
                
                # Crossfade automatico al final del mix acumulado
                mix_total = mix_total.append(cancion_siguiente, crossfade=TIEMPO_CROSSFADE)

        # 3. Exportar
        mix_total.export(ARCHIVO_SALIDA, format="mp3")
        print(f"Sesion exportada: {ARCHIVO_SALIDA}")
        
        if os.path.exists(ruta_voz): os.remove(ruta_voz)
            
    except Exception as e:
        print(f"Error mezcla: {e}")

def main():
    estado = cargar_estado()
    biblioteca = cargar_biblioteca()
    
    # Seleccion Dinamica (1, 2 o 3 canciones)
    playlist = seleccionar_bloque_dinamico(biblioteca)
    
    if not playlist: 
        print("Faltan canciones.")
        return

    # Imprimir resumen del bloque
    print("Playlist del bloque:")
    for c in playlist:
        print(f" - {c['titulo']} ({c['bpm']} BPM)")

    try:
        # Guion Avanzado
        guion = generar_guion_avanzado(playlist, estado)
        print(f"Livi dice: {guion}")
        
        # Generar Audio
        archivo_voz = asyncio.run(generar_audio_tts(guion))
        
        # Mezclar todo el bloque
        crear_sesion_mix(archivo_voz, playlist)
        
        # Guardar estado (recordamos la ULTIMA cancion del bloque)
        guardar_estado(playlist[-1])
        
        # Play
        os.startfile(ARCHIVO_SALIDA)
        
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    main()