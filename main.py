import os
import json
import asyncio
import requests
import pygame
import speech_recognition as sr
import edge_tts
import pyautogui
import pyperclip
import mss
import tempfile
import uuid
from PIL import Image
import time

# -------------------------
# MEMORIA
# -------------------------
MEMORY_FILE = "memory.json"


def load_memory():
    if os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, "r") as f:
            return json.load(f)
    return {}


def save_memory(mem):
    with open(MEMORY_FILE, "w") as f:
        json.dump(mem, f, indent=4)


memory = load_memory()
chat_history = []

# -------------------------
# VOZ (INTERRUMPIBLE)
# -------------------------
pygame.mixer.init()
stop_speaking = False


async def speak_async(text):
    global stop_speaking
    stop_speaking = False

    try:
        if pygame.mixer.music.get_busy():
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()
    except:
        pass

    await asyncio.sleep(0.1)

    audio_file = os.path.join(
        tempfile.gettempdir(),
        f"nova_{uuid.uuid4().hex}.mp3"
    )

    communicate = edge_tts.Communicate(text, "es-MX-JorgeNeural")
    await communicate.save(audio_file)

    pygame.mixer.music.load(audio_file)
    pygame.mixer.music.play()

    while pygame.mixer.music.get_busy():
        if stop_speaking:
            pygame.mixer.music.stop()
            break
        await asyncio.sleep(0.1)

    try:
        pygame.mixer.music.unload()
    except:
        pass

    try:
        os.remove(audio_file)
    except:
        pass


def speak(text):
    print("NOVA:", text)
    try:
        asyncio.run(speak_async(text))
    except Exception as e:
        print("Error de voz:", e)


# -------------------------
# ESCUCHAR (INTERRUPCIÓN)
# -------------------------
listener = sr.Recognizer()


def listen():
    global stop_speaking

    with sr.Microphone() as source:
        listener.adjust_for_ambient_noise(source)
        try:
            # Puedes ajustar el timeout si notas que tarda en reaccionar
            audio = listener.listen(source, timeout=10, phrase_time_limit=10)
            stop_speaking = True 
            command = listener.recognize_google(audio, language="es-MX")
            print("Usuario:", command)
            return command.lower()
        except:
            return ""


# -------------------------
# IA TEXTO (OLLAMA)
# -------------------------
def ask_ollama(question):
    chat_history.append(f"Usuario: {question}")
    contexto = "\n  ".join(chat_history[-10:])
    memoria = json.dumps(memory)

    prompt = f"""
Eres NOVA, un asistente tipo Jarvis.

Memoria del usuario:
{memoria}

Conversación:
{contexto}

Responde natural y breve.
"""
    try:
        response = requests.post(
            "http://localhost:11434/api/generate",
            json={
                "model": "llama3",
                "prompt": prompt,
                "stream": False
            }
        )
        respuesta = response.json()["response"]
        chat_history.append(f"NOVA: {respuesta}")
        return respuesta
    except Exception as e:
        print("Error al conectar con Ollama:", e)
        return "Tengo problemas para conectarme a mi cerebro local."


# -------------------------
# MEMORIA SIMPLE
# -------------------------
def memory_system(command):
    if "recuerda que" in command:
        dato = command.replace("recuerda que", "").strip()
        if "recuerdos" not in memory:
            memory["recuerdos"] = []
        memory["recuerdos"].append(dato)
        save_memory(memory)
        speak("Lo recordaré")
        return True

    if "que recuerdas" in command:
        if "recuerdos" in memory and len(memory["recuerdos"]) > 0:
            texto = ". ".join(memory["recuerdos"])
            speak(f"Recuerdo que {texto}")
        else:
            speak("No recuerdo nada aún")
        return True

    return False


# -------------------------
# ABRIR PROGRAMAS
# -------------------------
programas = {
    "youtube": "https://youtube.com",
    "google": "https://google.com",
    "discord": r"C:\Users\TU_USUARIO\AppData\Local\Discord\Update.exe --processStart Discord.exe",
    "steam": r"C:\Program Files (x86)\Steam\Steam.exe",
    "vscode": r"C:\Users\TU_USUARIO\AppData\Local\Programs\Microsoft VS Code\Code.exe",
    "bloc de notas": "notepad",
    "calculadora": "calc",
    "camara": "microsoft.windows.camera:"
}


def open_program(command):
    command = command.lower()
    if not command.startswith("abre"):
        return False

    nombre = command.replace("abre", "").strip()

    if nombre in programas:
        ruta = programas[nombre]
        try:
            if ruta.startswith("http"):
                os.system(f"start {ruta}")
            elif ruta in ["notepad", "calc"] or ":" in ruta:
                os.system(f"start {ruta}")
            else:
                os.startfile(ruta)
            speak(f"Abriendo {nombre}")
            return True
        except Exception as e:
            speak("No pude abrirlo")
            print("Error:", e)
            return True
    return False


# -------------------------
# MAIN
# -------------------------
def run():
    speak("Sistema Nova iniciado")
    conversation_mode = False
    last_interaction = time.time()

    while True:
        command = listen()

        if command == "":
            # Si estamos en modo conversación y no habla, checar timeout
            if conversation_mode and (time.time() - last_interaction > 10):
                conversation_mode = False
                print("[Modo conversación desactivado por inactividad]")
            continue

        # Lógica de modo conversación (Conversación Activa)
        if conversation_mode and (time.time() - last_interaction > 10):
            conversation_mode = False

        if not conversation_mode:
            if command.strip() == "nova":
                speak("Sí, te escucho")
                conversation_mode = True
                last_interaction = time.time()
                continue

            if "nova" not in command:
                continue

            command = command.replace("nova", "").strip()
        else:
            last_interaction = time.time()

        # Procesar comandos válidos
        if command == "":
            speak("Sí, dime")
            continue

        if "apagar" in command or "apagate" in command:
            speak("Apagando sistema")
            break

        # MEMORIA
        if memory_system(command):
            continue

        # ABRIR PROGRAMAS
        if open_program(command):
            continue

        # IA (OLLAMA)
        respuesta = ask_ollama(command)
        speak(respuesta)


# -------------------------
# START
# -------------------------
if __name__ == "__main__":
    run()
