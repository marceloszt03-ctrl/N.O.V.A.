"""
NOVA, versión de TEXTO: escribes en la consola y NOVA contesta escrito.

Todo el "cerebro" (modelo, personalidad, módulos) está en nova_nucleo_claude.py,
compartido con la versión de voz (N.O.V.A.BETA.claude.py).
Para cerrar: "salir", "nova, salir", "adiós" o Ctrl+C.
"""

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import nova_nucleo_claude as nucleo  # noqa: E402

print("Código: NOVA texto (núcleo compartido)")


# -------------------------
# "HABLAR" (solo texto en esta versión)
# -------------------------
def speak(text):
    print("NOVA:", text)


# -------------------------
# LOOP PRINCIPAL
# -------------------------
if __name__ == "__main__":
    historial = []
    nucleo.iniciar(speak)

    while True:
        try:
            pregunta = input("Tú: ")
        except (KeyboardInterrupt, EOFError):  # Ctrl+C: salir sin error
            print()
            break

        pregunta = nucleo.quitar_nova(pregunta)
        if nucleo.es_salida(pregunta):
            break
        if not pregunta:
            speak("Dime.")
            continue

        nucleo.procesar(pregunta, historial, speak)

    speak("Hasta pronto.")
