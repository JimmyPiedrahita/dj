import json
import random
import os
import time
import asyncio
import warnings
import shutil
import threading
import queue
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

# Configuración Voz Dinámica
ARCHIVO_REFERENCIA = "referencia.wav"
IDIOMA_CLON = "es"

# Voces disponibles para variedad
VOCES_DISPONIBLES = [
    {"voz": "es-CO-SalomeNeural", "genero": "femenino", "pais": "Colombia"},
]

# Rangos de parámetros de voz para variación natural
RANGO_VELOCIDAD = (-5, 10)  # Porcentaje
RANGO_TONO = (-2, 4)  # Hz

# Archivos
ARCHIVO_BIBLIOTECA = "biblioteca.json"
ARCHIVO_SALIDA_A = "sesion_live_A.mp3"
ARCHIVO_SALIDA_B = "sesion_live_B.mp3"
ARCHIVO_ESTADO = "estado_dj.json"
TIEMPO_CROSSFADE = 8000 
TIEMPO_EXPIRACION = 1800

# Contador global para evitar repeticiones
historial_estilos = []
historial_aperturas = []
contador_bloques = 0 

# Inits
genai.configure(api_key=API_KEY_GEMINI)
pygame.mixer.init()

# Conexión Hugging Face - Qwen3 TTS y Coqui
client_qwen = None
print("Conectando con Qwen3 TTS...")
try:
    client_qwen = Client("Qwen/Qwen3-TTS")
    print("Qwen3 TTS Conectado.")
except Exception as e:
    print(f"Qwen3 TTS no disponible: {e}.")

client_coqui = None
print("Conectando con Coqui XTTS...")
try:
    client_coqui = Client("coqui/xtts") 
    print("Coqui XTTS Conectado.")
except Exception as e:
    print(f"Coqui XTTS no disponible: {e}.")

# --- GESTION DE MEMORIA ---
def cargar_estado():
    if not os.path.exists(ARCHIVO_ESTADO): return None
    try:
        with open(ARCHIVO_ESTADO, 'r', encoding='utf-8') as f: return json.load(f)
    except: return None

def guardar_estado(ultima_cancion, estilo_usado, tipo_intervencion):
    global historial_estilos
    historial_estilos.append(estilo_usado)
    if len(historial_estilos) > 5:
        historial_estilos = historial_estilos[-5:]
    
    estado = {
        "ultima_cancion": ultima_cancion['titulo'],
        "ultimo_artista": ultima_cancion['artista'],
        "ultimo_genero": ultima_cancion.get('genero', 'variado'),
        "ultimo_bpm": ultima_cancion.get('bpm', 120),
        "ultimo_estilo": estilo_usado,
        "tipo_intervencion": tipo_intervencion,
        "historial_estilos": historial_estilos,
        "timestamp": time.time()
    }
    with open(ARCHIVO_ESTADO, 'w', encoding='utf-8') as f: json.dump(estado, f)

# --- SELECCIÓN DE PARÁMETROS DE VOZ DINÁMICOS ---
def obtener_parametros_voz(energia_bloque="media"):
    """Genera parámetros de voz variables según la energía del bloque"""
    voz_seleccionada = random.choice(VOCES_DISPONIBLES)
    
    # Ajustar velocidad y tono según energía
    if energia_bloque == "alta":
        velocidad = random.randint(5, 12)
        tono = random.randint(1, 5)
    elif energia_bloque == "baja":
        velocidad = random.randint(-8, 0)
        tono = random.randint(-3, 1)
    else:
        velocidad = random.randint(RANGO_VELOCIDAD[0], RANGO_VELOCIDAD[1])
        tono = random.randint(RANGO_TONO[0], RANGO_TONO[1])
    
    signo_vel = "+" if velocidad >= 0 else ""
    signo_tono = "+" if tono >= 0 else ""
    
    return {
        "voz": voz_seleccionada["voz"],
        "velocidad": f"{signo_vel}{velocidad}%",
        "tono": f"{signo_tono}{tono}Hz",
        "info": voz_seleccionada
    }

def calcular_energia_bloque(playlist):
    """Calcula la energía promedio del bloque basada en BPM"""
    if not playlist:
        return "media"
    bpm_promedio = sum(c.get('bpm', 120) for c in playlist) / len(playlist)
    if bpm_promedio > 130:
        return "alta"
    elif bpm_promedio < 100:
        return "baja"
    return "media"

# --- MOTOR PRINCIPAL ---
def cargar_biblioteca():
    with open(ARCHIVO_BIBLIOTECA, 'r', encoding='utf-8') as f: return json.load(f)

def seleccionar_bloque_dinamico(datos, estado_previo=None):
    global contador_bloques
    contador_bloques += 1
    
    if len(datos) < 3: return None
    
    # Variar cantidad de canciones de forma más dinámica
    if contador_bloques % 5 == 0:
        # Cada 5 bloques, hacer uno especial largo
        cantidad = random.choices([3, 4], weights=[60, 40], k=1)[0]
    elif contador_bloques % 3 == 0:
        # Cada 3 bloques, posibilidad de canción única
        cantidad = random.choices([1, 2, 3], weights=[40, 40, 20], k=1)[0]
    else:
        cantidad = random.choices([2, 3], weights=[55, 45], k=1)[0]
    
    playlist = []
    
    # Evitar repetir la última canción del estado previo
    canciones_disponibles = datos.copy()
    if estado_previo:
        canciones_disponibles = [c for c in datos if c['titulo'] != estado_previo.get('ultima_cancion')]
    
    if not canciones_disponibles:
        canciones_disponibles = datos.copy()
    
    playlist.append(random.choice(canciones_disponibles))
    
    print(f"\n🎵 Planificando bloque #{contador_bloques} con {cantidad} canción(es)")
    
    while len(playlist) < cantidad:
        bpm_objetivo = playlist[-1]['bpm']
        genero_actual = playlist[-1].get('genero', '')
        
        # Buscar candidatos por BPM similar y género compatible
        candidatos = [
            c for c in datos 
            if c not in playlist 
            and (bpm_objetivo * 0.88) <= c['bpm'] <= (bpm_objetivo * 1.12)
        ]
        
        # Preferir mismo género ocasionalmente
        if candidatos and random.random() > 0.4:
            mismo_genero = [c for c in candidatos if c.get('genero') == genero_actual]
            if mismo_genero:
                candidatos = mismo_genero
        
        if candidatos:
            playlist.append(random.choice(candidatos))
        else:
            restantes = [c for c in datos if c not in playlist]
            if restantes:
                playlist.append(random.choice(restantes))
            else:
                break
    
    return playlist

def decidir_tipo_intervencion(estado_previo, playlist, contador):
    """Decide qué tipo de intervención hacer para evitar repetitividad"""
    global historial_aperturas
    
    # Si es el primer bloque, forzar bienvenida
    if contador == 1:
        return "bienvenida"
    
    tipos = {
        "presentacion_cancion": 20,       # Presenta la canción actual
        "anticipacion": 15,               # Genera expectativa sobre lo que viene
        "comentario_ambiente": 15,        # Habla del momento, la vibra
        "transicion_suave": 20,           # Conecta con lo anterior sutilmente (MÁS FRECUENTE)
        "silencio_musical": 10,           # Solo deja que suene (retorna None)
        "historia_anecdota": 15,          # Historia más larga (REEMPLAZA dato_curioso)
        "energia_pura": 5,                # Solo expresiones de energía
    }
    
    # Evitar repetir el mismo tipo seguido
    if estado_previo and estado_previo.get('tipo_intervencion'):
        ultimo_tipo = estado_previo['tipo_intervencion']
        if ultimo_tipo in tipos:
            tipos[ultimo_tipo] = max(5, tipos[ultimo_tipo] - 20)
    
    # Forzar variedad periódica
    if contador % 5 == 0:
        tipos["historia_anecdota"] = 40
    elif contador % 7 == 0:
        tipos["silencio_musical"] = 40
    
    opciones = list(tipos.keys())
    pesos = list(tipos.values())
    
    return random.choices(opciones, weights=pesos, k=1)[0]

def generar_guion_avanzado(playlist, estado_previo, tipo_intervencion):
    global historial_aperturas
    
    if tipo_intervencion == "silencio_musical":
        print("🔇 Dejando que la música hable...")
        return None
    
    # Definir longitud y estilo según el contexto
    limite_palabras = 30
    modo_discurso = "Natural y fluido"
    
    if tipo_intervencion == "bienvenida":
        limite_palabras = 65
        modo_discurso = "Cálida, extendida y envolvente (INTRO)"
    elif tipo_intervencion == "historia_anecdota":
        limite_palabras = 60
        modo_discurso = "Detallada, interesante y narrativa"
    elif tipo_intervencion == "transicion_suave":
        limite_palabras = 12
        modo_discurso = "Muy breve, minimalista, casi un susurro"
    elif tipo_intervencion == "energia_pura":
        limite_palabras = 6
        modo_discurso = "Impacto inmediato, grito de energía"
    elif tipo_intervencion == "presentacion_cancion":
        limite_palabras = 25
        modo_discurso = "Directa y cool"

    print(f"📝 Generando guion ({tipo_intervencion}) [Max: {limite_palabras} words]...")
    c1 = playlist[0]
    siguientes = playlist[1:]
    
    # Estilos de personalidad más variados
    estilos_personalidad = [
        "ENERGETICA_FESTIVA",
        "INTIMA_EMOTIVA", 
        "CONOCEDORA_COOL",
        "ESPONTANEA_DIVERTIDA",
        "MISTERIOSA_PROFUNDA",
        "AMIGABLE_CERCANA"
    ]
    
    # Evitar repetir estilos recientes
    estilos_disponibles = [e for e in estilos_personalidad if e not in historial_estilos[-3:]]
    if not estilos_disponibles:
        estilos_disponibles = estilos_personalidad
    
    estilo_actual = random.choice(estilos_disponibles)
    
    # Aperturas variadas (Omitir si es historia o bienvenida para no cortar el flow)
    apertura = ""
    if tipo_intervencion not in ["historia_anecdota", "bienvenida"]:
        aperturas_variadas = [
            "Sin saludo inicial",
            "Empezar con onomatopeya",
            "Directo al grano",
            "Pregunta retórica corta",
            "Exclamación de vibe"
        ]
        apertura = random.choice([a for a in aperturas_variadas if a not in historial_aperturas[-2:]])
        historial_aperturas.append(apertura)
        if len(historial_aperturas) > 4: historial_aperturas = historial_aperturas[-4:]
    else:
        apertura = "Inicio natural narrativo"
    
    # Contexto inteligente
    contexto_previo = ""
    mencionar_anterior = False
    
    if estado_previo and (time.time() - estado_previo['timestamp']) < 1800 and tipo_intervencion != "bienvenida":
        # Solo mencionar ocasionalmente
        if random.random() < 0.2:
            mencionar_anterior = True
            contexto_previo = f"(Veníamos de {estado_previo['ultimo_artista']})"
    
    # Info siguiente
    info_siguiente = ""
    if siguientes and random.random() > 0.7 and tipo_intervencion != "transicion_suave":
        info_siguiente = f"Luego: '{siguientes[0]['titulo']}'."
    
    # Prompts específicos por tipo de intervención
    prompts_por_tipo = {
        "bienvenida": f"""
Esta es la PRIMERA intervención de la sesión.
Da la bienvenida a los oyentes a la sesión de 'DJ Livi'.
Presenta la primera canción: '{c1['titulo']}' de {c1['artista']}.
Invita a quedarse, promete buena energía.
""",
        "historia_anecdota": f"""
Cuenta una anécdota o dato CURIOSO y POCO CONOCIDO sobre {c1['artista']} o la canción '{c1['titulo']}'.
Tómate el tiempo de contarlo bien (tienes más palabras).
Hazlo sonar como un secreto o algo exclusivo.
""",
        "presentacion_cancion": f"""
Presenta '{c1['titulo']}' de {c1['artista']}.
Estilo: {c1.get('genero', 'variado')}.
NO uses frases de relleno. Di algo sobre el ritmo o la vibra.
""",
        "anticipacion": f"""
Crea hype por lo que empieza a sonar sin decir el nombre aún.
Describe la sensación (ej: "Siente este bajo", "Se viene algo clásico").
La canción es '{c1['titulo']}' ({c1['artista']}).
""",
        "comentario_ambiente": f"""
Habla de la atmósfera actual.
Suena '{c1['titulo']}'.
Conecta la música con el estado de ánimo (noche, fiesta, relax).
""",
        "transicion_suave": f"""
Haz un puente verbal casi invisible entre lo anterior y '{c1['titulo']}'.
Muy pocas palabras. Fluidez total.
""",
        "energia_pura": f"""
Solo una exclamación o frase de pura adrenalina.
Sobre '{c1['titulo']}'.
"""
    }
    
    prompt_especifico = prompts_por_tipo.get(tipo_intervencion, prompts_por_tipo["presentacion_cancion"])
    
    prompt = f"""
Eres 'Livi', DJ (Persona real, empática, cero robótica).
Estilo actual: {estilo_actual.replace('_', ' ').lower()}.
Situación: {modo_discurso}.

{prompt_especifico}
{contexto_previo}
{info_siguiente}

REGLAS DE ORO:
1. Máximo {limite_palabras} palabras. (RESPETA ESTO ESTRICTAMENTE)
2. {apertura}.
3. Lenguaje: Español neutro con toques frescos/latinos sutiles.
4. NO uses: "Espero que les guste", "Hola a todos" (salvo bienvenida), "Aquí les traigo".
5. Si es 'transicion_suave', sé MUY breve. Si es 'historia', explayate.
6. Si mencionas la canción, intégrala en la frase, no digas "La canción es...".
"""
    
    modelos = ['gemma-3-27b-it', 'gemini-1.5-flash', 'gemini-1.5-pro']
    for m in modelos:
        try:
            model = genai.GenerativeModel(m)
            response = model.generate_content(prompt)
            if response.text:
                texto = response.text.replace("*", "").replace('"', '').strip()
                for prefijo in ["Livi:", "DJ Livi:", "Locutora:"]:
                    if texto.startswith(prefijo):
                        texto = texto[len(prefijo):].strip()
                return texto, estilo_actual
        except Exception as e:
            continue
    
    # Fallbacks adaptados a longitud
    if tipo_intervencion == "transicion_suave":
        return f"{c1['artista']} en la mezcla.", estilo_actual
    
    fallbacks = [
        f"Subiendo el nivel con {c1['artista']} y su tema {c1['titulo']}.",
        f"La vibra perfecta con {c1['titulo']}.",
        f"Esto es {c1['artista']}, disfrútalo.",
    ]
    return random.choice(fallbacks), estilo_actual

# --- FUNCION DE VOZ HIBRIDA ---
async def generar_audio_inteligente(texto, salida="voz_dj.mp3", params_voz=None):
    
    if params_voz is None:
        params_voz = obtener_parametros_voz()
    
    # 1. Intento Qwen3 TTS
    if client_qwen:
        print(f"🎙️ Intentando generar voz (Qwen3 TTS)...")
        try:
            loop = asyncio.get_event_loop()
            resultado_qwen, estado = await loop.run_in_executor(None, lambda: client_qwen.predict(
                text=texto,
                language="Spanish",
                speaker="Vivian",
                instruct="Una locutora de radio enérgica, fluida y natural.",
                model_size="1.7B",
                api_name="/generate_custom_voice"
            ))
            if resultado_qwen and os.path.exists(resultado_qwen):
                shutil.move(resultado_qwen, salida)
                return salida
        except Exception as e:
            print(f"⚠️ Fallo Qwen3 TTS ({e}). Pasando a respaldo (Coqui)...")

    # 2. Intento Coqui (Clonación)
    if client_coqui and os.path.exists(ARCHIVO_REFERENCIA):
        print(f"🎙️ Intentando clonar voz (Coqui XTTS)...")
        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, lambda: client_coqui.predict(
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
            print(f"⚠️ Fallo Coqui ({e}). Pasando a respaldo (Edge)...")

    # 3. Respaldo Edge-TTS con parámetros dinámicos
    print(f"🎙️ Generando voz ({params_voz['info']['pais']}, vel:{params_voz['velocidad']}, tono:{params_voz['tono']})...")
    try:
        comunicate = edge_tts.Communicate(
            text=texto, 
            voice=params_voz['voz'], 
            rate=params_voz['velocidad'], 
            pitch=params_voz['tono']
        )
        await comunicate.save(salida)
        return salida
    except Exception as e:
        print(f"❌ Error voz: {e}")
        return None

def crear_sesion_mix(ruta_voz, playlist, archivo_salida, con_voz=True):
    # print(f"🎛️ Mezclando en {archivo_salida}...") 
    try:
        mix = AudioSegment.from_file(playlist[0]['ruta'])
        
        if con_voz and ruta_voz and os.path.exists(ruta_voz):
            voz = AudioSegment.from_file(ruta_voz) + 2
            dur = len(voz)
            if dur > len(mix): dur = len(mix) - 2000

            intro = mix[:dur + 1500] - 12
            resto = mix[dur + 1500:]
            
            mix = intro.overlay(voz, position=0).append(resto, crossfade=800)
        
        if len(playlist) > 1:
            for i in range(1, len(playlist)):
                sig = AudioSegment.from_file(playlist[i]['ruta'])
                # Variar el crossfade para mayor dinamismo
                crossfade_var = random.randint(6000, 10000)
                mix = mix.append(sig, crossfade=crossfade_var)

        mix.export(archivo_salida, format="mp3")
        if ruta_voz and os.path.exists(ruta_voz): 
            try:
                os.remove(ruta_voz)
            except: pass
        # print(f"✅ Listo: {archivo_salida}")
    except Exception as e:
        print(f"❌ Error mezcla: {e}")

def procesar_bloque_completo(biblioteca, estado_previo, archivo_salida):
    """Encapsula toda la lógica de generación de un bloque"""
    global contador_bloques
    
    # Incrementamos contador aquí (ojo: en hilos concurrentes esto podría ser race condition
    # pero como tenemos un solo hilo productor a la vez, está bien)
    contador_bloques += 1
    local_contador = contador_bloques
    
    playlist = seleccionar_bloque_dinamico(biblioteca, estado_previo)
    if not playlist: return None

    # Decidir tipo de intervención
    tipo_intervencion = decidir_tipo_intervencion(estado_previo, playlist, local_contador)
    
    # Calcular energía y obtener parámetros de voz
    energia = calcular_energia_bloque(playlist)
    params_voz = obtener_parametros_voz(energia)
    
    # Generar guion
    resultado_guion = generar_guion_avanzado(playlist, estado_previo, tipo_intervencion)
    
    estilo_usado = "SILENCIO"
    guion_texto = None
    
    if resultado_guion is None:
        # Silencio musical - solo reproducir sin voz
        crear_sesion_mix(None, playlist, archivo_salida, con_voz=False)
    else:
        guion_texto, estilo_usado = resultado_guion
        # print(f"({local_contador}) Generando audio para: {tipo_intervencion}")
        
        # Ejecutar asyncio.run en este hilo (seguro porque es thread nuevo)
        archivo_voz = asyncio.run(generar_audio_inteligente(guion_texto, salida=f"voz_{local_contador}.mp3", params_voz=params_voz))
        
        if archivo_voz:
            crear_sesion_mix(archivo_voz, playlist, archivo_salida, con_voz=True)
        else:
            crear_sesion_mix(None, playlist, archivo_salida, con_voz=False)
            
    return {
        "playlist": playlist,
        "estilo": estilo_usado,
        "tipo": tipo_intervencion,
        "guion": guion_texto,
        "archivo": archivo_salida,
        "contador": local_contador
    }

def tarea_preparar_siguiente(biblioteca, estado_simulado, archivo_salida, cola_resultado):
    """Wrapper para hilo"""
    try:
        res = procesar_bloque_completo(biblioteca, estado_simulado, archivo_salida)
        cola_resultado.put(res)
    except Exception as e:
        print(f"Error fatal en background thread: {e}")
        cola_resultado.put(None)

def reproducir(archivo):
    print(f"▶️ REPRODUCIENDO BLOQUE: {archivo}")
    if not os.path.exists(archivo): return
    pygame.mixer.music.load(archivo)
    pygame.mixer.music.play()
    while pygame.mixer.music.get_busy():
        time.sleep(1) 
    pygame.mixer.music.unload() 

def main():
    global contador_bloques
    print("=" * 50)
    print("🎧 DJ LIVI - SISTEMA PARALELO NON-STOP")
    print("=" * 50)
    
    biblioteca = cargar_biblioteca()
    if not biblioteca: 
        print("❌ No se encontró biblioteca.json")
        return
    
    # 1. Preparar PRIMER bloque (Síncrono para empezar bien)
    print("⏳ Generando primera mezcla (esto toma unos segundos)...")
    contador_bloques = 0 # Reiniciar
    datos_actuales = procesar_bloque_completo(biblioteca, cargar_estado(), ARCHIVO_SALIDA_A)
    
    if not datos_actuales:
        print("❌ No se pudo generar el bloque inicial.")
        return

    archivo_actual = ARCHIVO_SALIDA_A
    archivo_siguiente = ARCHIVO_SALIDA_B
    
    while True:
        try:
            # Mostrar info del bloque que VA a sonar
            playlist = datos_actuales['playlist']
            print(f"\n🎵 BLOQUE #{datos_actuales['contador']} ON AIR:")
            for i, c in enumerate(playlist, 1): 
                print(f"   {i}. {c['titulo']} - {c['artista']}")
            
            if datos_actuales['guion']:
                print(f"💬 Livi: {datos_actuales['guion']}")

            # Guardar estado AHORA (antes de empezar a sonar y antes de calcular el siguiente)
            # Esto sirve de base para el siguiente
            guardar_estado(playlist[-1], datos_actuales['estilo'], datos_actuales['tipo'])
            
            # --- PREPARACIÓN BACKGROUND DEL SIGUIENTE ---
            # Simulamos el estado con el que terminará este bloque actual
            estado_simulado = {
                "ultima_cancion": playlist[-1]['titulo'],
                "ultimo_artista": playlist[-1]['artista'],
                "ultimo_genero": playlist[-1].get('genero', 'variado'),
                "ultimo_bpm": playlist[-1].get('bpm', 120),
                "ultimo_estilo": datos_actuales['estilo'],
                "tipo_intervencion": datos_actuales['tipo'],
                "historial_estilos": historial_estilos, # Global
                "timestamp": time.time()
            }
            
            cola_bg = queue.Queue()
            hilo_bg = threading.Thread(
                target=tarea_preparar_siguiente,
                args=(biblioteca, estado_simulado, archivo_siguiente, cola_bg)
            )
            print("⚙️  (Procesando siguiente bloque en background...)")
            hilo_bg.start()
            
            # --- REPRODUCCIÓN (Bloqueante para Main, Paralelo al Hilo BG) ---
            reproducir(archivo_actual)
            
            # --- SINCRONIZACIÓN ---
            # Al terminar la música, esperamos que el hilo haya terminado (join)
            # Si la música duró más que la generación (lo normal), esto es instantáneo.
            hilo_bg.join()
            datos_siguientes = cola_bg.get()
            
            if not datos_siguientes:
                print("⚠️ Error generando siguiente bloque. Reintentando síncronamente...")
                # Fallback síncrono si falló el hilo
                datos_siguientes = procesar_bloque_completo(biblioteca, estado_simulado, archivo_siguiente)
                if not datos_siguientes: break
            
            # SWAP para el siguiente ciclo
            datos_actuales = datos_siguientes
            archivo_actual, archivo_siguiente = archivo_siguiente, archivo_actual
            
            print("\n🔁 Cambio de bloque instantáneo...")
            
        except KeyboardInterrupt:
            print("\n👋 Apagando sistema...")
            break
        except Exception as e:
            print(f"❌ Error crítico loop: {e}")
            time.sleep(5)

if __name__ == "__main__":
    main()