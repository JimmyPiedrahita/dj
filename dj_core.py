import json
import random
import os
import asyncio
import google.generativeai as genai
import edge_tts

# --- CONFIGURACIÓN ---
API_KEY_GEMINI = os.getenv("API_KEY_GEMINI")

# Opciones de voces Femeninas:
# "es-CO-SalomeNeural" (Colombia - Recomendada)
# "es-MX-DaliaNeural" (México)
# "es-ES-ElviraNeural" (España)
# "es-AR-ElenaNeural" (Argentina)
VOZ_DJ = "es-CO-SalomeNeural" 

# Ajustes de energía (Velocidad y Tono)
VELOCIDAD = "+30%"  # +20% a +30% es ideal para radio
TONO = "+2Hz"       # Puedes probar "+2Hz" para hacerla más aguda o "-2Hz" más grave

ARCHIVO_BIBLIOTECA = "biblioteca.json"

genai.configure(api_key=API_KEY_GEMINI)

# 1. CARGAR
def cargar_biblioteca():
    with open(ARCHIVO_BIBLIOTECA, 'r', encoding='utf-8') as f:
        return json.load(f)

# 2. SELECCIONAR
def seleccionar_bloque(datos):
    if len(datos) < 2: return None
    return random.sample(datos, 2)

# 3. GEMINI (El Guion)
def generar_guion(cancion1, cancion2):
    print("🧠 La DJ está pensando qué decir...")
    
    prompt = f"""
    Eres una DJ de radio llamada 'Livi'. Tu voz es femenina, dulce pero con mucha energía.
    
    Vas a presentar:
    1. '{cancion1['titulo']}' de {cancion1['artista']}.
    2. Luego vendrá: '{cancion2['titulo']}' de {cancion2['artista']}.

    Instrucciones:
    - Escribe un texto MUY CORTO (máximo 25 palabras).
    - NO saludes con "Hola", ve directo al grano como en la radio.
    - Ejemplo de estilo: "Subimos el volumen con lo nuevo de Shakira y prepárense porque luego aterriza Feid."
    - Solo dame el texto para leer.
    """
    
    model = genai.GenerativeModel('gemma-3-1b-it')
    response = model.generate_content(prompt)
    return response.text.replace("*", "").strip()

# 4. VOZ (Edge-TTS con Ajustes)
async def generar_audio_tts(texto, salida="voz_dj.mp3"):
    print(f"🗣️ Grabando voz (Velocidad {VELOCIDAD})...")
    
    # Aquí aplicamos la magia de la velocidad y el tono
    comunicate = edge_tts.Communicate(
        text=texto, 
        voice=VOZ_DJ, 
        rate=VELOCIDAD, 
        pitch=TONO
    )
    await comunicate.save(salida)
    print(f"✅ Audio guardado en: {salida}")

# --- MAIN ---
def main():
    biblioteca = cargar_biblioteca()
    bloque = seleccionar_bloque(biblioteca)
    
    if not bloque: return

    c1 = bloque[0]
    c2 = bloque[1]
    
    try:
        guion = generar_guion(c1, c2)
        print(f"📜 Guion: {guion}")
        asyncio.run(generar_audio_tts(guion))
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    main()