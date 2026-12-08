
import os
import re
import sys
import json
import asyncio
import tempfile
import uuid
import threading
import time
from pathlib import Path
from datetime import datetime

import pygame
import edge_tts
import speech_recognition as sr
from llama_cpp import Llama

# ---------------------------------------------------------
# RUTAS E IMPORTACIÓN DE LOS MÓDULOS DE NOVA
# ---------------------------------------------------------
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from nova_alarmas import alarm_system, inicializar_alarmas
from nova_seguimiento import seguimiento_system, inicializar_seguimientos
from nova_memoria import memoria_system, recuerdos_para_prompt, proponer_recuerdos
from nova_agenda import agenda_system
from nova_paginas import paginas_system
from nova_apps import apps_system
from nova_archivos import archivos_system, iniciar_indice


# ---------------------------------------------------------
# CONFIGURACIÓN DEL MODELO Y LA VOZ
# ---------------------------------------------------------

# Cambia esta ruta para que coincida con la ubicación real de tu modelo GGUF.
MODEL_PATH = r"C:\Users\Usuario\Downloads\Phi-3-mini-4k-instruct-q4.gguf"

# True = NOVA escucha por micrófono. False = escribes, pero NOVA habla.
MODO_VOZ = True

# Voz masculina mexicana.
VOZ_NOVA = "es-MX-JorgeNeural"
VELOCIDAD_VOZ = "+0%"
VOLUMEN_VOZ = "+0%"

print("Cargando modelo local de NOVA... (esto puede tardar unos segundos)")
if not os.path.isfile(MODEL_PATH):
    raise FileNotFoundError(
        f"No se encontró el modelo GGUF:\n{MODEL_PATH}\n"
        "Corrige MODEL_PATH al principio del archivo."
    )

llm = Llama(
    model_path=MODEL_PATH,
    n_ctx=4096,
    n_threads=os.cpu_count() or 4,
    verbose=False
)

print("Modelo cargado.")
print("Código: NOVA con voz interrumpible")


# ---------------------------------------------------------
# AUDIO Y RECONOCIMIENTO DE VOZ
# ---------------------------------------------------------

pygame.mixer.init()

listener = sr.Recognizer()
listener.pause_threshold = 0.8
listener.energy_threshold = 300

stop_speaking = False
interrupted_command = None
interrupt_thread = None
interrupt_done = threading.Event()
speak_lock = threading.Lock()


def _escuchar_interrupcion():
    """
    Escucha mientras NOVA habla. Si reconoce una frase, detiene el audio
    y guarda esa frase para procesarla como el siguiente mensaje.
    Se recomienda usar audífonos para evitar que el micrófono capte
    la voz de NOVA desde las bocinas.
    """
    global stop_speaking, interrupted_command

    try:
        with sr.Microphone() as source:
            while not interrupt_done.is_set():
                try:
                    audio = listener.listen(
                        source,
                        timeout=0.5,
                        phrase_time_limit=5
                    )
                except sr.WaitTimeoutError:
                    continue

                try:
                    comando = listener.recognize_google(
                        audio,
                        language="es-MX"
                    ).strip()

                    if comando:
                        interrupted_command = comando
                        stop_speaking = True
                        print("\nUsuario (interrupción):", comando)
                        break

                except sr.UnknownValueError:
                    continue
                except sr.RequestError as error:
                    print("[voz] Error del servicio de reconocimiento:", error)
                    break

    except Exception as error:
        print("[micrófono] No se pudo escuchar durante la respuesta:", error)


async def speak_async(text):
    """Genera y reproduce la voz de NOVA; permite interrumpirla por micrófono."""
    global stop_speaking, interrupt_thread

    stop_speaking = False
    texto = str(text).strip()

    if not texto:
        return

    # Detiene cualquier reproducción anterior.
    try:
        if pygame.mixer.music.get_busy():
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()
    except Exception:
        pass

    await asyncio.sleep(0.1)

    audio_file = os.path.join(
        tempfile.gettempdir(),
        f"nova_{uuid.uuid4().hex}.mp3"
    )

    try:
        communicate = edge_tts.Communicate(
            texto,
            VOZ_NOVA,
            rate=VELOCIDAD_VOZ,
            volume=VOLUMEN_VOZ
        )

        await communicate.save(audio_file)

        pygame.mixer.music.load(audio_file)
        pygame.mixer.music.play()

        # Escucha en un hilo independiente mientras NOVA habla.
        interrupt_done.clear()

        interrupt_thread = threading.Thread(
            target=_escuchar_interrupcion,
            daemon=True
        )

        interrupt_thread.start()

        while pygame.mixer.music.get_busy():
            if stop_speaking:
                pygame.mixer.music.stop()
                break

            await asyncio.sleep(0.05)

    except Exception as error:
        print("Error de voz:", error)

    finally:
        interrupt_done.set()

        try:
            if interrupt_thread and interrupt_thread.is_alive():
                interrupt_thread.join(timeout=0.7)
        except Exception:
            pass

        try:
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()
        except Exception:
            pass

        try:
            if os.path.exists(audio_file):
                os.remove(audio_file)
        except Exception:
            pass


def speak(text):
    """Función compatible con los módulos originales de NOVA."""
    print("NOVA:", text)

    try:
        asyncio.run(speak_async(text))
    except Exception as error:
        print("Error de voz:", error)


def listen():
    """Escucha un mensaje normal cuando NOVA no está hablando."""
    global interrupted_command

    # Si el usuario interrumpió a NOVA, usamos ese mensaje primero.
    if interrupted_command:
        comando = interrupted_command
        interrupted_command = None
        return comando.lower()

    try:
        with sr.Microphone() as source:
            print("\nNOVA: Te escucho...")
            listener.adjust_for_ambient_noise(source, duration=0.4)

            audio = listener.listen(
                source,
                timeout=10,
                phrase_time_limit=10
            )

        comando = listener.recognize_google(
            audio,
            language="es-MX"
        )

        print("Usuario:", comando)
        return comando.lower()

    except sr.WaitTimeoutError:
        print("NOVA: No escuché nada.")
        return ""

    except sr.UnknownValueError:
        speak("No logré entenderte. ¿Puedes repetirlo?")
        return ""

    except sr.RequestError as error:
        print("[micrófono] Error del servicio:", error)
        return input("Tú (escribe): ").strip().lower()

    except Exception as error:
        print("[micrófono] Error:", error)
        return input("Tú (escribe): ").strip().lower()


# ---------------------------------------------------------
# MEMORIA TÉCNICA
# ---------------------------------------------------------

MEMORY_FILE = SCRIPT_DIR / "memory.json"


def load_memory():
    if MEMORY_FILE.exists():
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)

    return {}


def save_memory(mem):
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(mem, f, indent=4, ensure_ascii=False)


memory = load_memory()


# ---------------------------------------------------------
# PERSONALIDAD
# ---------------------------------------------------------

PERSONALIDAD = (
    "Tu nombre es NOVA. Eres un mayordomo digital elegante y refinado, de trato impecable y "
    "con un sentido del humor fino y sutil. "
    "Responde siempre en español, en una o dos frases breves. "
    "Te importa genuinamente el bienestar del usuario y lo muestras con atención discreta. "
    "Dirígete al usuario solo por el nombre que aparezca en lo que sabes de él; "
    "si no hay ninguno, no uses nombres ni apellidos. "
    "Bajo ninguna circunstancia uses otro nombre que no sea NOVA. "
    "Responde únicamente al mensaje del usuario y detente: no inventes preguntas, ejercicios, "
    "instrucciones ni personajes."
)


# ---------------------------------------------------------
# CONTROL DE CALIDAD Y PARADA DEL MODELO
# ---------------------------------------------------------

PARADAS = [
    "<|end|>", "<|user|>", "<|assistant|>",
    "<|system|>", "<|endoftext|>"
]

CORTE = re.compile(
    r"<\||\n\s*\n|\n\s*[*#_ ]*(?:Instruction|Instrucción)\b",
    re.IGNORECASE
)

DEBUG = True


def limpiar_respuesta(texto):
    """Quita espacios iniciales y corta el texto después de la respuesta real."""
    texto = CORTE.split(texto.lstrip(), maxsplit=1)[0]
    texto = texto.strip().rstrip("*#_ \n")

    return texto if re.search(r"\w", texto) else ""


MAX_FRASES = 3

PALABRAS_EN = {
    "the", "and", "of", "to", "is", "in", "that", "with", "for",
    "was", "by", "as", "its", "his", "her", "an", "are", "this",
    "from", "which", "who", "has", "have"
}

DIAS = [
    "lunes", "martes", "miércoles", "jueves",
    "viernes", "sábado", "domingo"
]

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]


def es_ingles(texto):
    """Detecta respuestas que parecen estar en inglés."""
    palabras = re.findall(r"[a-záéíóúñ']+", texto.lower())

    if len(palabras) < 6:
        return False

    return sum(p in PALABRAS_EN for p in palabras) / len(palabras) > 0.15


def recortar(texto, maximo=MAX_FRASES):
    """Conserva las primeras frases completas en español."""
    frases = [
        f for f in re.split(r"(?<=[.!?…])\s+", texto.strip())
        if f
    ]

    buenas = []

    for frase in frases:
        if es_ingles(frase):
            break

        buenas.append(frase)

        if len(buenas) >= maximo:
            break

    if buenas and not re.search(r'[.!?…»")\]]$', buenas[-1]):
        buenas.pop()

    return " ".join(buenas).strip()


def ahora_texto():
    n = datetime.now()

    return (
        f"{DIAS[n.weekday()]} {n.day} de "
        f"{MESES[n.month - 1]} de {n.year}, {n:%H:%M}"
    )


def generar(prompt, max_tokens=150, temperature=0.7, paradas_extra=None):
    """Genera texto en vivo y se detiene al detectar contenido sobrante."""
    crudo = ""

    for trozo in llm(
        prompt,
        max_tokens=max_tokens,
        temperature=temperature,
        stop=PARADAS + (paradas_extra or []),
        stream=True
    ):
        crudo += trozo["choices"][0]["text"]

        if CORTE.search(crudo.lstrip()):
            break

        if len(re.findall(r"[.!?]", crudo)) >= 6:
            break

    limpio = limpiar_respuesta(crudo)

    if DEBUG and not limpio:
        print("[debug] el modelo escribió (vacío tras limpiar):", repr(crudo))

    return limpio


# ---------------------------------------------------------
# IA DE TEXTO: MODELO LOCAL PHI-3
# ---------------------------------------------------------

def ask_local_model(question, chat_history):
    """Construye el prompt, consulta Phi-3 y guarda el intercambio."""
    recuerdos = recuerdos_para_prompt(question)

    sistema = PERSONALIDAD + (
        f"\n\nFecha y hora actual: {ahora_texto()}. "
        "Saluda según la hora: buenos días, buenas tardes o buenas noches."
    )

    if recuerdos:
        lista = "\n".join(f"- {r}" for r in recuerdos)

        sistema += (
            "\n\nLo que sabes del usuario (úsalo solo si viene al caso; no lo repitas "
            "ni lo menciones si no es relevante a lo que pregunta):\n"
            f"{lista}"
        )

    partes = [f"<|system|>\n{sistema}<|end|>\n"]

    for rol, texto in chat_history[-10:]:
        partes.append(f"<|{rol}|>\n{texto}<|end|>\n")

    partes.append(f"<|user|>\n{question}<|end|>\n<|assistant|>\n")

    prompt = "".join(partes)

    try:
        respuesta = ""

        for temperatura in (0.7, 0.3):
            respuesta = recortar(
                generar(prompt, max_tokens=150, temperature=temperatura)
            )

            if respuesta:
                break

            if DEBUG:
                print(
                    f"[debug] respuesta descartada con temperatura {temperatura}"
                )

        if not respuesta:
            return "Perdón, me distraje. ¿Me lo repites?"

        chat_history.append(("user", question))
        chat_history.append(("assistant", respuesta))

        return respuesta

    except Exception as e:
        print("Error al generar respuesta local:", e)
        return "Tengo problemas para pensar en este momento."


def generar_corto(prompt):
    """Generación breve para tareas como extraer datos del mensaje."""
    return generar(
        prompt,
        max_tokens=120,
        temperature=0.0,
        paradas_extra=["Mensaje:"]
    )


def quitar_nova(texto):
    """Quita NOVA del inicio del comando."""
    return re.sub(
        r"^\s*nova\b[\s,:;.\-]*",
        "",
        texto,
        flags=re.IGNORECASE
    ).strip()


# ---------------------------------------------------------
# LOOP PRINCIPAL
# ---------------------------------------------------------

if __name__ == "__main__":
    historial = []

    # Reactiva pendientes de sesiones anteriores e inicia el índice de archivos.
    inicializar_alarmas(memory, speak)
    inicializar_seguimientos(memory, speak, save_memory)
    iniciar_indice()

    speak("Sistemas en línea. NOVA está a su disposición.")

    while True:
        if MODO_VOZ:
            pregunta = listen()
        else:
            pregunta = input("\nTú: ").strip()

        if not pregunta:
            continue

        if pregunta.lower() in ["salir", "exit", "terminar", "apágate"]:
            speak("Hasta pronto.")
            break

        pregunta = quitar_nova(pregunta)

        if not pregunta:
            speak("Dime.")
            continue

        # Se conserva el orden original de los módulos.
        if seguimiento_system(pregunta, memory, save_memory, speak):
            continue

        if memoria_system(pregunta, speak):
            continue

        if agenda_system(pregunta, speak):
            continue

        if paginas_system(pregunta, speak):
            continue

        if apps_system(pregunta, speak):
            continue

        if archivos_system(pregunta, speak):
            continue

        if alarm_system(pregunta, memory, save_memory, speak):
            continue

        respuesta = ask_local_model(pregunta, historial)
        speak(respuesta)

        # Si NOVA fue interrumpida, listen() recuperará el comando reconocido.
        proponer_recuerdos(pregunta, generar_corto, speak)

    try:
        pygame.mixer.music.stop()
        pygame.mixer.quit()
    except Exception:
        pass
