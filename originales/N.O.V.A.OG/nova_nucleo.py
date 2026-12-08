"""
Núcleo ("cerebro") de NOVA, compartido por la versión de texto y la de voz.

Antes N.O.V.A.ALPHA.PY y N.O.V.A.BETA.PY tenían cada uno su propia copia de
todo esto (personalidad, modelo, limpieza de respuestas, orden de módulos) y se
fueron separando: por ejemplo, BETA descartaba respuestas de una sola frase sin
punto final. Ahora las dos versiones usan este archivo, así un arreglo aquí
sirve para ambas.

Lo que cada versión pone por su cuenta es solo cómo escucha (teclado o
micrófono) y cómo habla (texto o voz): se le pasa a procesar() como `speak`.
"""

import os
import re
import sys
from pathlib import Path
from datetime import datetime

# Permite importar los módulos hermanos aunque se lance desde otra carpeta.
# (Tiene que ir ANTES de importar los módulos nova_*.)
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from llama_cpp import Llama  # noqa: E402
from nova_json import cargar_json, guardar_json  # noqa: E402
from nova_alarmas_copia import (  # noqa: E402
    alarm_system, inicializar_alarmas)
from nova_seguimiento_copia import (  # noqa: E402
    seguimiento_system, inicializar_seguimientos)
from nova_memoria_copia import (  # noqa: E402
    memoria_system, recuerdos_para_prompt, proponer_recuerdos)
from nova_agenda_copia import agenda_system  # noqa: E402
from nova_paginas_copia import paginas_system  # noqa: E402
from nova_apps import apps_system  # noqa: E402
from nova_archivos import archivos_system, iniciar_indice  # noqa: E402


# -------------------------
# CONFIGURACIÓN DEL MODELO
# -------------------------
# Para usar otro modelo sin tocar el código, define la variable de entorno
# NOVA_MODELO con la ruta del .gguf.
MODEL_PATH = os.environ.get(
    "NOVA_MODELO",
    r"C:\Users\Usuario\Downloads\Phi-3-mini-4k-instruct-q4.gguf",
)

print("Cargando modelo local de NOVA... (esto puede tardar unos segundos)")
if not os.path.isfile(MODEL_PATH):
    raise FileNotFoundError(
        f"No se encontró el modelo GGUF:\n{MODEL_PATH}\n"
        "Corrige MODEL_PATH en nova_nucleo.py o define NOVA_MODELO."
    )
llm = Llama(
    model_path=MODEL_PATH,
    n_ctx=4096,
    n_threads=os.cpu_count() or 4,
    verbose=False,
)
print("Modelo cargado.")


# -------------------------
# MEMORIA TÉCNICA (alarmas y seguimientos pendientes)
# Los recuerdos personales viven aparte, en recuerdos.json
# -------------------------
MEMORY_FILE = SCRIPT_DIR / "memory.json"


def load_memory():
    return cargar_json(MEMORY_FILE, {})


def save_memory(mem):
    guardar_json(MEMORY_FILE, mem)


memory = load_memory()


# -------------------------
# PERSONALIDAD (cámbiala aquí sin tocar nada más)
# -------------------------
PERSONALIDAD = (
    "Tu nombre es NOVA. Eres un mayordomo digital elegante y refinado, de "
    "trato impecable y con un sentido del humor fino y sutil. "
    "Responde siempre en español, en una o dos frases breves. "
    "Te importa genuinamente el bienestar del usuario y lo muestras con "
    "atención discreta. "
    "Dirígete al usuario solo por el nombre que aparezca en lo que sabes de "
    "él; si no hay ninguno, no uses nombres ni apellidos. "
    "Bajo ninguna circunstancia uses otro nombre que no sea NOVA. "
    "Responde únicamente al mensaje del usuario y detente: no inventes "
    "preguntas, ejercicios, instrucciones ni personajes."
)


# -------------------------
# CÓMO SE DETIENE EL MODELO
# -------------------------
# Phi-3 a veces, al terminar de contestar, sigue "escribiendo" un documento
# inventado ("Instrucción 2 (Más difícil...)", personajes, etc.). Por eso la
# respuesta se recibe en vivo y se corta en cuanto aparece una señal de basura:
# una etiqueta (<|...), una línea en blanco DESPUÉS de haber empezado a
# responder, o "Instrucción".
PARADAS = ["<|end|>", "<|user|>", "<|assistant|>", "<|system|>",
           "<|endoftext|>"]
CORTE = re.compile(
    r"<\||\n\s*\n|\n\s*[*#_ ]*(?:Instruction|Instrucci[oó]n)\b",
    re.IGNORECASE,
)

DEBUG = True  # si la respuesta sale vacía, muestra lo que escribió el modelo


def limpiar_respuesta(texto):
    """Quita espacios del inicio y corta lo que venga después de la respuesta
    real. Solo símbolos (ej. "---") cuenta como vacío."""
    texto = CORTE.split(texto.lstrip(), maxsplit=1)[0]
    texto = texto.strip().rstrip("*#_ \n")
    return texto if re.search(r"\w", texto) else ""


# -------------------------
# CONTROL DE CALIDAD DE LA RESPUESTA
# -------------------------
MAX_FRASES = 3
PALABRAS_EN = {
    "the", "and", "of", "to", "is", "in", "that", "with", "for", "was",
    "by", "as", "its", "his", "her", "an", "are", "this", "from", "which",
    "who", "has", "have",
}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado",
        "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def es_ingles(texto):
    """True si el texto parece estar en inglés."""
    palabras = re.findall(r"[a-záéíóúñ']+", texto.lower())
    if len(palabras) < 6:
        return False
    return sum(p in PALABRAS_EN for p in palabras) / len(palabras) > 0.15


def recortar(texto, maximo=MAX_FRASES):
    """Se queda con las primeras frases en español: descarta lo que esté en
    inglés y una última frase a medias. Si solo hay UNA frase se conserva
    aunque no tenga punto final (BETA la borraba y NOVA decía "me distraje")."""
    frases = [f for f in re.split(r"(?<=[.!?…])\s+", texto.strip()) if f]
    buenas = []
    for f in frases:
        if es_ingles(f):
            break
        buenas.append(f)
        if len(buenas) >= maximo:
            break
    if len(buenas) > 1 and not re.search(r"[.!?…\"»)\]]$", buenas[-1]):
        buenas.pop()  # frase cortada a la mitad
    return " ".join(buenas).strip()


def ahora_texto():
    n = datetime.now()
    return (f"{DIAS[n.weekday()]} {n.day} de {MESES[n.month - 1]} de "
            f"{n.year}, {n:%H:%M}")


def generar(prompt, max_tokens=150, temperature=0.7, paradas_extra=None):
    """Genera texto en vivo y se detiene apenas empieza la basura."""
    crudo = ""
    for trozo in llm(
        prompt,
        max_tokens=max_tokens,
        temperature=temperature,
        stop=PARADAS + (paradas_extra or []),
        stream=True,
    ):
        crudo += trozo["choices"][0]["text"]
        if CORTE.search(crudo.lstrip()):
            break  # terminó la respuesta y empezó la basura
        if len(re.findall(r"[.!?]", crudo)) >= 6:
            break  # ya hay de sobra para quedarse con las primeras frases
    limpio = limpiar_respuesta(crudo)
    if DEBUG and not limpio:
        print("[debug] el modelo escribió (vacío tras limpiar):", repr(crudo))
    return limpio


# -------------------------
# IA TEXTO (modelo local)
# -------------------------
def ask_local_model(question, chat_history):
    recuerdos = recuerdos_para_prompt(question)

    sistema = PERSONALIDAD + (
        f"\n\nFecha y hora actual: {ahora_texto()}. "
        "Saluda según la hora: buenos días, buenas tardes o buenas noches."
    )
    if recuerdos:
        lista = "\n".join(f"- {r}" for r in recuerdos)
        sistema += (
            "\n\nLo que sabes del usuario (úsalo solo si viene al caso; no lo "
            "repitas ni lo menciones si no es relevante a lo que pregunta):\n"
            f"{lista}"
        )

    # El historial guarda tuplas ("user"/"assistant", texto)
    partes = [f"<|system|>\n{sistema}<|end|>\n"]
    for rol, texto in chat_history[-10:]:
        partes.append(f"<|{rol}|>\n{texto}<|end|>\n")
    partes.append(f"<|user|>\n{question}<|end|>\n<|assistant|>\n")
    prompt = "".join(partes)

    try:
        respuesta = ""
        # Si la primera sale vacía o en inglés, reintenta más "serio"
        for temperatura in (0.7, 0.3):
            respuesta = recortar(
                generar(prompt, max_tokens=150, temperature=temperatura))
            if respuesta:
                break
            if DEBUG:
                print("[debug] respuesta descartada (vacía o en otro idioma) "
                      f"con temperatura {temperatura}")
        if not respuesta:
            return "Perdón, me distraje. ¿Me lo repites?"
        # Solo se guarda la respuesta limpia, para no contaminar los turnos
        chat_history.append(("user", question))
        chat_history.append(("assistant", respuesta))
        return respuesta
    except Exception as e:
        print("Error al generar respuesta local:", e)
        return "Tengo problemas para pensar en este momento."


def generar_corto(prompt):
    """Generación breve y sin aleatoriedad, para extraer datos del mensaje."""
    return generar(prompt, max_tokens=120, temperature=0.0,
                   paradas_extra=["Mensaje:"])


# -------------------------
# COMANDOS GENERALES
# -------------------------
SALIDAS = {"salir", "exit", "terminar", "apagate", "apágate", "adios",
           "adiós", "hasta luego"}


def quitar_nova(texto):
    """Quita 'nova' del inicio ("nova, recuerda que...")."""
    return re.sub(r"^\s*nova\b[\s,:;.\-]*", "", texto,
                  flags=re.IGNORECASE).strip()


def es_salida(texto):
    """True si el mensaje (ya sin 'nova') es para cerrar NOVA."""
    return texto.lower().strip(" .!¡,") in SALIDAS


def iniciar(speak):
    """Llama esto una vez al arrancar: reactiva lo pendiente de sesiones
    anteriores y empieza a indexar los archivos en segundo plano."""
    inicializar_alarmas(memory, speak)
    inicializar_seguimientos(memory, speak, save_memory)
    iniciar_indice()


def procesar(pregunta, historial, speak):
    """Atiende un mensaje (ya sin 'nova'). El orden importa: los módulos con
    respuestas pendientes ("sí"/"no") van primero, y los que abren cosas van
    de lo más específico (páginas) a lo más general (archivos)."""
    if seguimiento_system(pregunta, memory, save_memory, speak):
        return
    if memoria_system(pregunta, speak):
        return
    if agenda_system(pregunta, speak):
        return
    if paginas_system(pregunta, speak):
        return
    if apps_system(pregunta, speak):
        return
    if archivos_system(pregunta, speak):
        return
    if alarm_system(pregunta, memory, save_memory, speak):
        return

    speak(ask_local_model(pregunta, historial))

    # Si dijiste algo sobre ti, NOVA ofrece guardarlo (espera tu "sí"/"no")
    proponer_recuerdos(pregunta, generar_corto, speak)
