"""
NOVA FUSIÓN: NOVA + lo mejor de OpenUltron y OpenJarvis.

  De NOVA:        la personalidad en español de México, la voz interrumpible,
                  memoria con "¿lo guardo?", alarmas, recordatorios, agenda,
                  abrir apps, páginas y archivos, y el modelo local Phi-3.
  De OpenUltron:  comandos instantáneos sin IA, control de la PC (volumen,
                  música, brillo, bloquear, apagar con confirmación), clima,
                  búsqueda web, ver la pantalla, modo piloto, "di sí primero"
                  para lo riesgoso, ocultar contraseñas y llaves, y proveedores
                  de nube gratis (NVIDIA, OpenRouter).
  De OpenJarvis:  local primero (la nube solo cuando hace falta), trazas de
                  cada respuesta y un diagnóstico ("doctor").

Uso:
  python N.O.V.A.FUSION.claude.py              voz (si no hay micrófono, escrito)
  python N.O.V.A.FUSION.claude.py --texto      escribes y NOVA contesta por escrito
  python N.O.V.A.FUSION.claude.py --escrito    escribes y NOVA contesta hablando
  python N.O.V.A.FUSION.claude.py --diagnostico   revisa qué tienes instalado

Créditos y licencias: ver CREDITOS.md.
"""

import argparse
import importlib
import os
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import nova_cerebro_claude as cerebro  # noqa: E402

cerebro.cargar_llaves()  # antes de todo: llaves.env puede traer NOVA_MODELO, etc.

import nova_nucleo_claude as nucleo  # noqa: E402
from nova_comandos_claude import comando_instantaneo  # noqa: E402
from nova_seguridad_claude import confirmaciones  # noqa: E402
from nova_seguimiento_claude import ofrecer_seguimiento  # noqa: E402
from nova_memoria_claude import proponer_recuerdos  # noqa: E402

# True = solo atiende frases que digan "nova" (útil con más gente o la tele).
PALABRA_OBLIGATORIA = False


# ---------------------------------------------------------
# CEREBRO DE LA FUSIÓN: un mensaje -> lo que NOVA dice
# ---------------------------------------------------------
def procesar(pregunta, historial, speak):
    """El orden importa:
    1. ¿Había algo esperando un "sí"? (apagar la PC, un clic delicado...)
    2. Comandos instantáneos (volumen, música, clima...): sin modelo, al momento.
    3. Los módulos de NOVA (alarmas, memoria, agenda, apps...): sin modelo.
    4. El cerebro: local primero; Ollama o la nube si hace falta (con herramientas).
    5. Después de contestar: ofrecer seguimiento o guardar un recuerdo.
    """
    respuesta = confirmaciones.responder(pregunta)
    if respuesta is not None:
        speak(respuesta)
        return

    respuesta = comando_instantaneo(pregunta)
    if respuesta is not None:
        speak(respuesta)
        return

    if nucleo.modulos(pregunta, historial, speak):
        return

    texto, motor = cerebro.pensar(pregunta, historial)
    if nucleo.DEBUG and motor:
        print(f"[cerebro: {motor}]")
    speak(texto)

    if confirmaciones.hay_pendiente:
        return  # NOVA acaba de preguntar "¿seguro?": no encimar otra pregunta
    if not ofrecer_seguimiento(pregunta, speak):
        proponer_recuerdos(pregunta, cerebro.generar_corto, speak)


# ---------------------------------------------------------
# DIAGNÓSTICO (el "doctor" de OpenJarvis)
# ---------------------------------------------------------
OPCIONALES = [
    ("llama_cpp", "llama-cpp-python", "modelo local Phi-3"),
    ("edge_tts", "edge-tts", "voz de NOVA"),
    ("pygame", "pygame", "reproducir la voz"),
    ("speech_recognition", "SpeechRecognition", "escuchar"),
    ("pyaudio", "pyaudio", "micrófono"),
    ("apscheduler", "apscheduler", "alarmas y recordatorios"),
    ("psutil", "psutil", "batería, CPU y memoria"),
    ("PIL", "pillow", "capturas y ver la pantalla"),
    ("ddgs", "ddgs", "leer resultados de búsquedas y noticias"),
    ("pyperclip", "pyperclip", "leer el portapapeles"),
    ("uiautomation", "uiautomation", "modo piloto (Windows)"),
]


def diagnostico():
    ok = lambda b: "OK " if b else "-- "  # noqa: E731
    print("\n=== Diagnóstico de NOVA FUSIÓN ===\n")
    print(f"Sistema: {sys.platform}, Python {sys.version.split()[0]}"
          + ("" if os.name == "nt" else "  (el control de la PC solo funciona en Windows)"))

    print("\nCerebros:")
    ruta = nucleo._buscar_modelo()
    print(f"  {ok(ruta)}local   modelo .gguf: {ruta or 'no encontrado (opcional si tienes Ollama o nube)'}")
    hay_ollama = cerebro.ollama_disponible()
    print(f"  {ok(hay_ollama)}ollama  {cerebro._ollama_url()}  modelo: {cerebro._ollama_modelo()}"
          + ("" if hay_ollama else "  (no está abierto)"))
    prov = cerebro._proveedor()
    if prov:
        try:
            r = cerebro.chat_openai("nube", [{"role": "user", "content": "Di solo: listo"}], max_tokens=10)
            estado = f"responde ({(r.get('content') or '').strip()[:30]!r})"
            bien = True
        except Exception as e:
            estado, bien = f"FALLA: {str(e)[:120]}", False
        print(f"  {ok(bien)}nube    {prov[0]}  modelo: {prov[3]}  {estado}")
    else:
        print(f"  {ok(False)}nube    sin llave (copia llaves.env.ejemplo a llaves.env y pon una)")
    print(f"  Disponibles ahora: {', '.join(cerebro.motores_disponibles()) or 'ninguno'}")

    print("\nLibrerías:")
    for modulo, paquete, para in OPCIONALES:
        try:
            importlib.import_module(modulo)
            presente = True
        except Exception:
            presente = False
        print(f"  {ok(presente)}{paquete:<20} {para}"
              + ("" if presente else f"   ->  pip install {paquete}"))

    print("\nMicrófono:")
    try:
        import speech_recognition as sr
        nombres = sr.Microphone.list_microphone_names()
        print(f"  {ok(bool(nombres))}{len(nombres)} dispositivos de audio encontrados")
    except Exception as e:
        print(f"  {ok(False)}{e}")

    print("\nUso del cerebro:", cerebro.resumen_trazas())
    print()


# ---------------------------------------------------------
# LOOP PRINCIPAL
# ---------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="NOVA FUSIÓN")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--texto", action="store_true", help="todo por escrito")
    modo.add_argument("--escrito", action="store_true", help="escribes tú, NOVA habla")
    modo.add_argument("--diagnostico", action="store_true", help="revisa la instalación")
    args = parser.parse_args()

    if args.diagnostico:
        diagnostico()
        return

    if args.texto:
        def speak(texto):
            print("NOVA:", texto)

        def escuchar():
            return input("\nTú: ").strip()
        cerrar = None
    else:
        import nova_voz_claude as voz
        en_voz = voz.iniciar(modo_voz=not args.escrito)
        speak = voz.speak

        def escuchar():
            return voz.listen() if en_voz else input("\nTú: ").strip()
        cerrar = voz.cerrar

    print("Código: NOVA FUSIÓN (NOVA + OpenUltron + OpenJarvis)")
    nucleo.iniciar(speak, modelo_obligatorio=False)
    motores = cerebro.motores_disponibles()
    if not motores:
        print("[aviso] No hay ningún cerebro: solo funcionarán los comandos directos. "
              "Corre con --diagnostico para ver qué falta.")
    else:
        print(f"[cerebros disponibles: {', '.join(motores)}]")

    historial = []
    speak("Sistemas en línea. NOVA está a su disposición.")
    try:
        while True:
            pregunta = escuchar()
            if not pregunta:
                continue
            if PALABRA_OBLIGATORIA and not re.search(r"\bn[oó][vb]a\b", pregunta, flags=re.I):
                continue
            pregunta = nucleo.quitar_nova(pregunta)
            if nucleo.es_salida(pregunta):
                break
            if not pregunta:
                speak("Dime.")
                continue
            try:
                procesar(pregunta, historial, speak)
            except Exception as e:  # un error en un mensaje no debe cerrar a NOVA
                print("[error]", repr(e))
                speak("Algo falló con eso. Intentemos otra cosa.")
    except (KeyboardInterrupt, EOFError):
        print()

    speak("Hasta pronto.")
    if cerrar:
        cerrar()


if __name__ == "__main__":
    main()
