"""
NOVA, versión de VOZ: escucha por micrófono y contesta hablando
(voz de edge-tts). Mientras habla, puedes interrumpirla diciendo otra cosa,
o callarla con "para", "silencio" o "cállate".

Todo el "cerebro" (modelo, personalidad, módulos) está en nova_nucleo_claude.py,
compartido con la versión de texto (N.O.V.A.ALPHA.claude.py).
Para cerrar: "salir", "nova, apágate", "adiós" o Ctrl+C.
"""

import os
import re
import sys
import time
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

import nova_nucleo_claude as nucleo  # noqa: E402
from nova_util_claude import palabras  # noqa: E402


# ---------------------------------------------------------
# CONFIGURACIÓN DE LA VOZ
# ---------------------------------------------------------

# True = NOVA escucha por micrófono. False = escribes, pero NOVA habla.
MODO_VOZ = True

# True = solo atiende frases que digan "nova" (útil si hay más gente o la tele
# prendida). False = atiende todo lo que oiga, como antes.
PALABRA_OBLIGATORIA = False

# True = mientras habla, solo se interrumpe si dices "nova" o una palabra para
# callarla. Úsalo si NO tienes audífonos y NOVA se interrumpe con su propia voz.
SOLO_INTERRUMPIR_CON_NOVA = False

# Voz masculina mexicana.
VOZ_NOVA = "es-MX-JorgeNeural"
VELOCIDAD_VOZ = "+0%"
VOLUMEN_VOZ = "+0%"
IDIOMA = "es-MX"

# Palabras que solo callan a NOVA (no se mandan como pregunta).
PALABRAS_CALLAR = {"para", "alto", "silencio", "callate", "ya", "basta", "detente",
                   "stop", "espera", "shh", "sh", "ya callate", "ya para", "nova para",
                   "nova callate", "nova silencio", "nova alto"}

print("Código: NOVA voz interrumpible (núcleo compartido)")


# ---------------------------------------------------------
# AUDIO Y RECONOCIMIENTO DE VOZ
# ---------------------------------------------------------

pygame.mixer.init()

listener = sr.Recognizer()
listener.pause_threshold = 0.8
listener.energy_threshold = 300
listener.dynamic_energy_threshold = True

RECALIBRAR_CADA = 10 * 60  # segundos
_ultima_calibracion = 0.0

stop_speaking = False
interrupted_command = None
interrupt_thread = None
interrupt_done = threading.Event()
texto_actual = ""  # lo que NOVA está diciendo, para no confundirlo con el usuario
# Las alarmas y recordatorios hablan desde otro hilo: este candado hace que
# esperen su turno en vez de pisar la voz de NOVA.
speak_lock = threading.Lock()


def _calibrar(source, forzar=False):
    """Ajusta el micrófono al ruido del cuarto. Antes se hacía en CADA escucha
    (0.4 s de retraso cada vez); ahora al inicio y luego cada 10 minutos."""
    global _ultima_calibracion
    if forzar or time.time() - _ultima_calibracion > RECALIBRAR_CADA:
        listener.adjust_for_ambient_noise(source, duration=0.6)
        _ultima_calibracion = time.time()


def _es_eco(oido, dicho):
    """True si lo que oyó el micrófono es NOVA misma saliendo por las bocinas:
    la mayoría de sus palabras están en lo que NOVA está diciendo."""
    p_oido = palabras(oido)
    if not p_oido or not dicho:
        return False
    p_dicho = set(palabras(dicho))
    comunes = sum(p in p_dicho for p in p_oido)
    return comunes / len(p_oido) >= 0.6


def _escuchar_interrupcion():
    """
    Escucha mientras NOVA habla. Si reconoce una frase, detiene el audio.
    Si la frase era solo para callarla ("para", "silencio"), se descarta;
    si era otra cosa, se guarda para procesarla como el siguiente mensaje.
    """
    global stop_speaking, interrupted_command

    try:
        with sr.Microphone() as source:
            while not interrupt_done.is_set():
                try:
                    audio = listener.listen(source, timeout=0.5, phrase_time_limit=5)
                except sr.WaitTimeoutError:
                    continue
                if interrupt_done.is_set():
                    break

                try:
                    comando = listener.recognize_google(audio, language=IDIOMA).strip()
                except sr.UnknownValueError:
                    continue
                except sr.RequestError as error:
                    print("[voz] Error del servicio de reconocimiento:", error)
                    break

                if not comando or _es_eco(comando, texto_actual):
                    continue
                simple = " ".join(palabras(comando))
                menciona_nova = re.search(r"\bn[o]?[vb]a\b", simple) is not None
                if SOLO_INTERRUMPIR_CON_NOVA and not (menciona_nova or simple in PALABRAS_CALLAR):
                    continue

                stop_speaking = True
                if simple in PALABRAS_CALLAR:
                    print("\n[NOVA se calla]")
                else:
                    interrupted_command = comando
                    print("\nUsuario (interrupción):", comando)
                break

    except Exception as error:
        print("[micrófono] No se pudo escuchar durante la respuesta:", error)


async def speak_async(text):
    """Genera y reproduce la voz de NOVA; permite interrumpirla."""
    global stop_speaking, interrupt_thread, texto_actual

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

    audio_file = os.path.join(tempfile.gettempdir(), f"nova_{uuid.uuid4().hex}.mp3")

    try:
        communicate = edge_tts.Communicate(texto, VOZ_NOVA, rate=VELOCIDAD_VOZ,
                                           volume=VOLUMEN_VOZ)
        await communicate.save(audio_file)

        texto_actual = texto
        pygame.mixer.music.load(audio_file)
        pygame.mixer.music.play()

        # Escucha en un hilo independiente mientras NOVA habla (solo en modo voz).
        if MODO_VOZ:
            interrupt_done.clear()
            interrupt_thread = threading.Thread(target=_escuchar_interrupcion, daemon=True)
            interrupt_thread.start()

        while pygame.mixer.music.get_busy():
            if stop_speaking:
                pygame.mixer.music.stop()
                break
            await asyncio.sleep(0.05)

    except Exception as error:
        print("Error de voz:", error)

    finally:
        texto_actual = ""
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
        except KeyboardInterrupt:
            # Ctrl+C mientras habla = callarla, no cerrar el programa.
            try:
                pygame.mixer.music.stop()
            except Exception:
                pass
            print("[voz interrumpida]")
        except Exception as error:
            print("Error de voz:", error)


def listen():
    """Escucha un mensaje normal cuando NOVA no está hablando."""
    global interrupted_command

    # Si el usuario interrumpió a NOVA, se usa ese mensaje primero.
    if interrupted_command:
        comando, interrupted_command = interrupted_command, None
        return comando.lower()

    try:
        with sr.Microphone() as source:
            _calibrar(source)
            print("\nNOVA: Te escucho...")
            audio = listener.listen(source, timeout=10, phrase_time_limit=12)

        comando = listener.recognize_google(audio, language=IDIOMA)
        print("Usuario:", comando)
        return comando.lower()

    except sr.WaitTimeoutError:
        return ""
    except sr.UnknownValueError:
        # Antes decía "No logré entenderte" cada vez que había un ruido.
        print("[no entendí]")
        return ""
    except sr.RequestError as error:
        print("[micrófono] Sin conexión con el reconocimiento de voz:", error)
        return input("Tú (escribe): ").strip().lower()
    except Exception as error:
        print("[micrófono] Error:", error)
        return input("Tú (escribe): ").strip().lower()


def _microfono_disponible():
    try:
        with sr.Microphone() as source:
            _calibrar(source, forzar=True)
        return True
    except Exception as error:
        print(f"[micrófono] No encontré un micrófono ({error}). Cambio a modo escrito.")
        return False


# ---------------------------------------------------------
# LOOP PRINCIPAL
# ---------------------------------------------------------

if __name__ == "__main__":
    historial = []
    nucleo.iniciar(speak)

    if MODO_VOZ and not _microfono_disponible():
        MODO_VOZ = False

    speak("Sistemas en línea. NOVA está a su disposición.")

    try:
        while True:
            pregunta = listen() if MODO_VOZ else input("\nTú: ").strip()
            if not pregunta:
                continue

            if PALABRA_OBLIGATORIA and not re.search(
                    r"\bn[oó][vb]a\b", pregunta, flags=re.IGNORECASE):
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
