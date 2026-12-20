"""
Núcleo ("cerebro") de NOVA, compartido por la versión de texto y la de voz.

N.O.V.A.ALPHA.claude.py (texto) y N.O.V.A.BETA.claude.py (voz) usan este archivo, así un
arreglo aquí sirve para ambas. Lo que cada versión pone por su cuenta es solo
cómo escucha (teclado o micrófono) y cómo habla (texto o voz): se le pasa a
procesar() como `speak`.

Configuración por variables de entorno (opcionales):
  NOVA_MODELO  ruta del .gguf (si no, se usa MODEL_PATH o se busca uno solo)
  NOVA_HILOS   hilos del procesador para el modelo (por defecto: todos)
  NOVA_GPU     capas del modelo en la tarjeta de video (por defecto 0 = solo CPU)
  NOVA_DEBUG   1 para ver lo que el modelo escribió cuando la respuesta sale vacía
"""

import os
import re
import sys
import threading
from pathlib import Path
from datetime import datetime

# Permite importar los módulos hermanos aunque se lance desde otra carpeta.
# (Tiene que ir ANTES de importar los módulos nova_*.)
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from nova_json_claude import cargar_json, guardar_json  # noqa: E402
from nova_util_claude import palabras  # noqa: E402
from nova_alarmas_claude import alarm_system, inicializar_alarmas  # noqa: E402
from nova_seguimiento_claude import (  # noqa: E402
    seguimiento_system, inicializar_seguimientos, ofrecer_seguimiento)
from nova_memoria_claude import (  # noqa: E402
    memoria_system, recuerdos_para_prompt, proponer_recuerdos)
from nova_agenda_claude import agenda_system  # noqa: E402
from nova_paginas_claude import paginas_system  # noqa: E402
from nova_apps_claude import apps_system, iniciar_apps  # noqa: E402
from nova_archivos_claude import archivos_system, iniciar_indice  # noqa: E402


# -------------------------
# CONFIGURACIÓN DEL MODELO
# -------------------------
MODEL_PATH = os.environ.get(
    "NOVA_MODELO",
    r"C:\Users\Usuario\Downloads\Phi-3-mini-4k-instruct-q4.gguf",
)
N_CTX = 4096

llm = None                       # se carga en cargar_modelo() (lo llama iniciar())
_llm_candado = threading.Lock()  # el modelo no se debe usar desde dos hilos a la vez


def _buscar_modelo():
    """Si MODEL_PATH no existe, busca un .gguf en la carpeta de NOVA, en
    Descargas y en Documentos (prefiere los que se llamen Phi-3)."""
    if os.path.isfile(MODEL_PATH):
        return MODEL_PATH
    carpetas = [SCRIPT_DIR, SCRIPT_DIR / "modelos", Path.home() / "Downloads",
                Path.home() / "Descargas", Path.home() / "Documents",
                Path.home() / "Documentos"]
    encontrados = []
    for carpeta in carpetas:
        try:
            encontrados += sorted(carpeta.glob("*.gguf"))
        except OSError:
            continue
    if not encontrados:
        return None
    encontrados.sort(key=lambda p: ("phi-3" not in p.name.lower(), p.name))
    return str(encontrados[0])


def cargar_modelo():
    """Carga el modelo local una sola vez."""
    global llm
    if llm is not None:
        return llm
    from llama_cpp import Llama

    ruta = _buscar_modelo()
    if ruta is None:
        raise FileNotFoundError(
            f"No se encontró el modelo GGUF:\n{MODEL_PATH}\n"
            "Corrige MODEL_PATH en nova_nucleo_claude.py, define la variable NOVA_MODELO, "
            "o pon el .gguf en la carpeta de NOVA.")
    if ruta != MODEL_PATH:
        print(f"[aviso] No encontré {MODEL_PATH}; uso {ruta}")

    print("Cargando modelo local de NOVA... (esto puede tardar unos segundos)")
    llm = Llama(
        model_path=ruta,
        n_ctx=N_CTX,
        n_threads=int(os.environ.get("NOVA_HILOS", 0)) or os.cpu_count() or 4,
        n_gpu_layers=int(os.environ.get("NOVA_GPU", 0)),
        verbose=False,
    )
    print("Modelo cargado.")
    return llm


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
    "preguntas, ejercicios, instrucciones ni personajes. "
    "Tus respuestas se leen en voz alta: no uses listas, emojis, asteriscos "
    "ni símbolos."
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
    r"<\||\n\s*\n|\n\s*[*#_ ]*(?:Instruction|Instrucci[oó]n|Usuario|User|NOVA)\s*[:(\d]",
    re.IGNORECASE,
)

DEBUG = os.environ.get("NOVA_DEBUG", "1") != "0"


def limpiar_respuesta(texto):
    """Quita espacios del inicio, corta lo que venga después de la respuesta
    real y quita markdown (asteriscos, #) que suena feo en voz alta.
    Solo símbolos (ej. "---") cuenta como vacío."""
    texto = CORTE.split(texto.lstrip(), maxsplit=1)[0]
    texto = re.sub(r"^\s*(?:NOVA|Asistente|Assistant)\s*:\s*", "", texto, flags=re.IGNORECASE)
    texto = re.sub(r"[*#_`]+", "", texto)
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = texto.strip()
    return texto if re.search(r"\w", texto) else ""


# -------------------------
# CONTROL DE CALIDAD DE LA RESPUESTA
# -------------------------
MAX_FRASES = 3
PALABRAS_EN = {
    "the", "and", "of", "to", "is", "in", "that", "with", "for", "was",
    "by", "as", "its", "his", "her", "an", "are", "this", "from", "which",
    "who", "has", "have", "you", "your", "it", "be", "will", "can",
}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado",
        "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def es_ingles(texto):
    """True si el texto parece estar en inglés."""
    pals = re.findall(r"[a-záéíóúñ']+", texto.lower())
    if len(pals) < 6:
        return False
    return sum(p in PALABRAS_EN for p in pals) / len(pals) > 0.15


def recortar(texto, maximo=MAX_FRASES):
    """Se queda con las primeras frases en español: descarta lo que esté en
    inglés y una última frase a medias. Si solo hay UNA frase se conserva
    aunque no tenga punto final."""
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
    modelo = cargar_modelo()
    crudo = ""
    with _llm_candado:
        for trozo in modelo(
            prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            top_p=0.9,
            repeat_penalty=1.1,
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
MAX_HISTORIAL = 10  # mensajes (5 turnos) que se mandan al modelo


def _construir_prompt(question, chat_history):
    recuerdos = recuerdos_para_prompt(question)
    sistema = PERSONALIDAD + (
        f"\n\nFecha y hora actual: {ahora_texto()}. "
        # Antes decía "Saluda según la hora" y NOVA saludaba en CADA respuesta.
        "Si el usuario te saluda, responde con buenos días, buenas tardes o "
        "buenas noches según la hora; si no, no saludes."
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
    for rol, texto in chat_history[-MAX_HISTORIAL:]:
        partes.append(f"<|{rol}|>\n{texto}<|end|>\n")
    partes.append(f"<|user|>\n{question}<|end|>\n<|assistant|>\n")
    return "".join(partes)


def ask_local_model(question, chat_history):
    prompt = _construir_prompt(question, chat_history)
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
        del chat_history[:-MAX_HISTORIAL * 2]  # que la lista no crezca sin fin
        return respuesta
    except FileNotFoundError:
        raise
    except Exception as e:
        print("Error al generar respuesta local:", e)
        return "Tengo problemas para pensar en este momento."


def generar_corto(prompt):
    """Generación breve y sin aleatoriedad, para extraer datos del mensaje."""
    return generar(prompt, max_tokens=120, temperature=0.0,
                   paradas_extra=["Mensaje:"])


# -------------------------
# COMANDOS GENERALES (sin modelo: instantáneos y sin errores de fecha)
# -------------------------
SALIDAS = {"salir", "exit", "terminar", "apagate", "apagar", "apaga", "adios",
           "hasta luego", "hasta pronto", "cierrate", "desconectate",
           "apagate por favor", "adios nova", "apagar sistema"}

AYUDA = (
    "Puedo platicar contigo y recordar lo que me pidas. "
    "Puedo poner alarmas y recordatorios, llevar tu agenda de tareas, eventos y proyectos, "
    "abrir páginas, aplicaciones, archivos y carpetas, buscar en Google o YouTube, "
    "y decirte la hora y la fecha. Para salir, di: apágate."
)


def quitar_nova(texto):
    """Quita 'nova' del inicio o del final ("oye nova, recuerda que..." /
    "abre youtube, nova")."""
    texto = re.sub(r"^\s*(?:(?:oye|hey|ey|ok|okey|hola)[\s,]+)?n[oó][vb]a\b[\s,:;.\-]*", "",
                   texto, flags=re.IGNORECASE)
    texto = re.sub(r"[\s,]+n[oó][vb]a[\s.!?]*$", "", texto, flags=re.IGNORECASE)
    return texto.strip()


def es_salida(texto):
    """True si el mensaje (ya sin 'nova') es para cerrar NOVA."""
    return " ".join(palabras(texto)) in SALIDAS


def hora_texto(n=None):
    n = n or datetime.now()
    h = n.hour % 12 or 12
    momento = ("de la madrugada" if n.hour < 6 else "de la mañana" if n.hour < 12
               else "de la tarde" if n.hour < 19 else "de la noche")
    articulo = "Es la" if h == 1 else "Son las"
    if n.minute == 0:
        return f"{articulo} {h} en punto {momento}."
    return f"{articulo} {h} con {n.minute} {momento}."


def fecha_texto(n=None):
    n = n or datetime.now()
    return f"Hoy es {DIAS[n.weekday()]} {n.day} de {MESES[n.month - 1]} de {n.year}."


def basicos_system(pregunta, historial, speak):
    """Hora, fecha, ayuda y "nueva conversación". Regresa True si lo manejó."""
    cmd = " ".join(palabras(pregunta))
    if re.fullmatch(r"(?:me dices |dime |sabes )?(?:que|a que) horas? (?:es|son|tienes)(?: ahorita| ya)?", cmd) \
            or cmd in ("la hora", "hora"):
        speak(hora_texto())
        return True
    if re.fullmatch(r"(?:me dices |dime )?(?:que|cual es la) (?:dia|fecha)(?: es)?(?: hoy)?(?: es hoy)?", cmd) \
            or cmd in ("la fecha", "fecha", "que dia es hoy", "a cuanto estamos", "a que fecha estamos"):
        speak(fecha_texto())
        return True
    if cmd in ("ayuda", "que puedes hacer", "que sabes hacer", "comandos",
               "que haces", "que mas puedes hacer"):
        speak(AYUDA)
        return True
    if cmd in ("nueva conversacion", "olvida la conversacion", "cambiemos de tema",
               "reinicia la conversacion", "borra la conversacion"):
        historial.clear()
        speak("De acuerdo, empecemos de nuevo.")
        return True
    return False


# -------------------------
# ARRANQUE Y PROCESO
# -------------------------
def iniciar(speak, modelo_obligatorio=True):
    """Llama esto una vez al arrancar: carga el modelo, reactiva lo pendiente
    de sesiones anteriores y empieza a indexar apps y archivos en segundo plano.
    Con modelo_obligatorio=False (NOVA FUSIÓN) el modelo local es opcional:
    si no está, NOVA sigue con Ollama o la nube."""
    if modelo_obligatorio or _buscar_modelo():
        try:
            cargar_modelo()
        except Exception as e:
            if modelo_obligatorio:
                raise
            print(f"[aviso] No pude cargar el modelo local ({e}); sigo sin él.")
    inicializar_alarmas(memory, speak, save_memory)
    inicializar_seguimientos(memory, speak, save_memory)
    iniciar_indice()
    iniciar_apps()


def modulos(pregunta, historial, speak):
    """Pasa el mensaje por los módulos de NOVA (sin modelo). True si alguno lo atendió."""
    return bool(
        seguimiento_system(pregunta, memory, save_memory, speak)
        or memoria_system(pregunta, speak)
        or basicos_system(pregunta, historial, speak)
        or agenda_system(pregunta, speak)
        or alarm_system(pregunta, memory, save_memory, speak)
        or paginas_system(pregunta, speak)
        or apps_system(pregunta, speak)
        or archivos_system(pregunta, speak))


def procesar(pregunta, historial, speak):
    """Atiende un mensaje (ya sin 'nova'). El orden importa: los módulos con
    respuestas pendientes ("sí"/"no") van primero, y los que abren cosas van
    de lo más específico (páginas) a lo más general (archivos)."""
    if modulos(pregunta, historial, speak):
        return

    speak(ask_local_model(pregunta, historial))

    # Después de contestar: si sonó riesgoso, ofrece preguntar cómo te fue;
    # si no, y dijiste algo sobre ti, ofrece guardarlo (espera tu "sí"/"no").
    if not ofrecer_seguimiento(pregunta, speak):
        proponer_recuerdos(pregunta, generar_corto, speak)
