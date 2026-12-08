"""
NOVA, versión de VOZ: escucha por micrófono y contesta hablando
(voz de edge-tts). Mientras habla, puedes interrumpirla diciendo otra cosa.
Se recomienda usar audífonos para que el micrófono no capte la voz de NOVA.

Todo el "cerebro" (modelo, personalidad, módulos) está en nova_nucleo.py,
compartido con la versión de texto (N.O.V.A.ALPHA.copia.PY).
Para cerrar: "salir", "nova, apágate", "adiós" o Ctrl+C.
"""

import os
import sys
import asyncio
import tempfile
import uuid
import threading
from pathlib import Path

import pygame
import edge_tts
import speech_recognition as sr

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import nova_nucleo as nucleo  # noqa: E402


# ---------------------------------------------------------
# CONFIGURACIÓN DE LA VOZ
# ---------------------------------------------------------

# True = NOVA escucha por micrófono. False = escribes, pero NOVA habla.
MODO_VOZ = True

# Voz masculina mexicana.
VOZ_NOVA = "es-MX-JorgeNeural"
VELOCIDAD_VOZ = "+0%"
VOLUMEN_VOZ = "+0%"

print("Código: NOVA voz interrumpible (núcleo compartido)")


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
# Las alarmas y recordatorios hablan desde otro hilo: este candado hace que
# esperen su turno en vez de pisar la voz de NOVA (antes existía pero no se
# usaba).
speak_lock = threading.Lock()


def _escuchar_interrupcion():
    """
    Escucha mientras NOVA habla. Si reconoce una frase, detiene el audio
    y guarda esa frase para procesarla como el siguiente mensaje.
    """
    global stop_speaking, interrupted_command

    try:
        with sr.Microphone() as source:
            while not interrupt_done.is_set():
                try:
                    audio = listener.listen(source, timeout=0.5,
                                            phrase_time_limit=5)
                except sr.WaitTimeoutError:
                    continue

                try:
                    comando = listener.recognize_google(
                        audio, language="es-MX").strip()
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
    """Genera y reproduce la voz de NOVA; permite interrumpirla."""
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

    audio_file = os.path.join(tempfile.gettempdir(),
                              f"nova_{uuid.uuid4().hex}.mp3")

    try:
        communicate = edge_tts.Communicate(texto, VOZ_NOVA,
                                           rate=VELOCIDAD_VOZ,
                                           volume=VOLUMEN_VOZ)
        await communicate.save(audio_file)

        pygame.mixer.music.load(audio_file)
        pygame.mixer.music.play()

        # Escucha en un hilo independiente mientras NOVA habla.
        interrupt_done.clear()
        interrupt_thread = threading.Thread(target=_escuchar_interrupcion,
                                            daemon=True)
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
    """Escribe y dice el texto. Se puede llamar desde cualquier hilo."""
    print("NOVA:", text)
    with speak_lock:
        try:
            asyncio.run(speak_async(text))
        except Exception as error:
            print("Error de voz:", error)


def listen():
    """Escucha un mensaje normal cuando NOVA no está hablando."""
    global interrupted_command

    # Si el usuario interrumpió a NOVA, se usa ese mensaje primero.
    if interrupted_command:
        comando = interrupted_command
        interrupted_command = None
        return comando.lower()

    try:
        with sr.Microphone() as source:
            print("\nNOVA: Te escucho...")
            listener.adjust_for_ambient_noise(source, duration=0.4)
            audio = listener.listen(source, timeout=10, phrase_time_limit=10)

        comando = listener.recognize_google(audio, language="es-MX")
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
# LOOP PRINCIPAL
# ---------------------------------------------------------

if __name__ == "__main__":
    historial = []
    nucleo.iniciar(speak)

    speak("Sistemas en línea. NOVA está a su disposición.")

    try:
        while True:
            pregunta = listen() if MODO_VOZ else input("\nTú: ").strip()
            if not pregunta:
                continue

            # Primero se quita "nova", así "nova, apágate" también cierra
            pregunta = nucleo.quitar_nova(pregunta)
            if nucleo.es_salida(pregunta):
                break
            if not pregunta:
                speak("Dime.")
                continue

            nucleo.procesar(pregunta, historial, speak)
    except (KeyboardInterrupt, EOFError):  # Ctrl+C: salir sin error
        print()

    speak("Hasta pronto.")
    try:
        pygame.mixer.music.stop()
        pygame.mixer.quit()
    except Exception:
        pass
