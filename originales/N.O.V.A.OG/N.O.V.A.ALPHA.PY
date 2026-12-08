import os
import re
import sys
import json
from pathlib import Path
from datetime import datetime
from llama_cpp import Llama
from nova_alarmas import alarm_system, inicializar_alarmas
from nova_seguimiento import seguimiento_system, inicializar_seguimientos
from nova_memoria import memoria_system, recuerdos_para_prompt, proponer_recuerdos# noqa
from nova_agenda import agenda_system
from nova_paginas import paginas_system
from nova_apps import apps_system
from nova_archivos import archivos_system, iniciar_indice

# Permite importar los módulos hermanos aunque el script se lance desde otra carpeta.# noqa
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))


# -------------------------
# CONFIGURACIÓN DEL MODELO
# -------------------------
MODEL_PATH = r"C:\Users\Usuario\Downloads\Phi-3-mini-4k-instruct-q4.gguf"

print("Cargando modelo local de NOVA... (esto puede tardar unos segundos)")
llm = Llama(
    model_path=MODEL_PATH,
    n_ctx=4096,
    n_threads=os.cpu_count(),
    verbose=False
)
print("Modelo cargado.")
print("Código: NOVA con parada reforzada v5")


# -------------------------
# MEMORIA TÉCNICA (alarmas y seguimientos pendientes)
# Los recuerdos personales viven aparte, en recuerdos.json (nova_memoria.py)
# -------------------------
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


# -------------------------
# "HABLAR" (por ahora solo texto; cuando juntes la voz, cambia esto por tu speak() real)# noqa
# -------------------------
def speak(text):
    print("NOVA:", text)


# -------------------------
# PERSONALIDAD (cámbiala aquí sin tocar nada más)
# -------------------------
PERSONALIDAD = (
    "Tu nombre es NOVA. Eres un mayordomo digital elegante y refinado, de trato impecable y "# noqa
    "con un sentido del humor fino y sutil. "
    "Responde siempre en español, en una o dos frases breves. "
    "Te importa genuinamente el bienestar del usuario y lo muestras con atención discreta. "# noqa
    "Dirígete al usuario solo por el nombre que aparezca en lo que sabes de él; "# noqa
    "si no hay ninguno, no uses nombres ni apellidos. "
    "Bajo ninguna circunstancia uses otro nombre que no sea NOVA. "
    "Responde únicamente al mensaje del usuario y detente: no inventes preguntas, ejercicios, "# noqa
    "instrucciones ni personajes."
)


# -------------------------
# CÓMO SE DETIENE EL MODELO
# -------------------------
# Phi-3 a veces, al terminar de contestar, sigue "escribiendo" un documento inventado# noqa
# ("Instrucción 2 (Más difícil...)", personajes como DANTE, etc.). Para frenarlo, la respuesta# noqa
# se recibe EN VIVO, trozo por trozo, y se corta en cuanto aparece una señal de basura:# noqa
# una etiqueta (<|...), una línea en blanco DESPUÉS de haber empezado a responder, o "Instrucción".# noqa
# (Las líneas en blanco ANTES de empezar se ignoran: el modelo a veces arranca con ellas.)# noqa
PARADAS = ["<|end|>", "<|user|>", "<|assistant|>", "<|system|>", "<|endoftext|>"]# noqa
CORTE = re.compile(r"<\||\n\s*\n|\n\s*[*#_ ]*(?:Instruction|Instrucci[oó]n)\b")

DEBUG = True  # si la respuesta sale vacía, imprime lo que el modelo escribió, para poder diagnosticarlo# noqa


def limpiar_respuesta(texto):
    """Quita los espacios del inicio y corta todo lo que venga después de la respuesta real."""# noqa
    texto = CORTE.split(texto.lstrip(), maxsplit=1)[0]
    texto = texto.strip().rstrip("*#_ \n")
    return texto if re.search(r"\w", texto) else ""  # solo símbolos (ej. "---") cuenta como vacío# noqa


# -------------------------
# CONTROL DE CALIDAD DE LA RESPUESTA
# -------------------------
MAX_FRASES = 3
PALABRAS_EN = {"the", "and", "of", "to", "is", "in", "that", "with", "for", "was", "by", "as",# noqa
               "its", "his", "her", "an", "are", "this", "from", "which", "who", "has", "have"}# noqa
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]# noqa
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",# noqa
         "septiembre", "octubre", "noviembre", "diciembre"]


def es_ingles(texto):
    """True si el texto parece estar en inglés (el modelo a veces se desvía de idioma)."""# noqa
    palabras = re.findall(r"[a-záéíóúñ']+", texto.lower())
    if len(palabras) < 6:
        return False
    return sum(p in PALABRAS_EN for p in palabras) / len(palabras) > 0.15


def recortar(texto, maximo=MAX_FRASES):
    """Se queda con las primeras frases en español: descarta lo que esté en inglés# noqa
    y una última frase a medias (cuando el modelo llegó al tope de palabras)."""# noqa
    frases = [f for f in re.split(r"(?<=[.!?…])\s+", texto.strip()) if f]
    buenas = []
    for f in frases:
        if es_ingles(f):
            break
        buenas.append(f)
        if len(buenas) >= maximo:
            break
    if len(buenas) > 1 and not re.search(r"[.!?…\"»)]$", buenas[-1]):
        buenas.pop()  # frase cortada a la mitad
    return " ".join(buenas).strip()


def ahora_texto():
    n = datetime.now()
    return f"{DIAS[n.weekday()]} {n.day} de {MESES[n.month - 1]} de {n.year}, {n:%H:%M}"# noqa


def generar(prompt, max_tokens=150, temperature=0.7, paradas_extra=None):
    """Genera texto en vivo y se detiene apenas empieza la basura. Regresa la respuesta ya limpia."""# noqa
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
            break  # ya terminó la respuesta y empezó la basura: no se sigue generando# noqa
        if len(re.findall(r"[.!?]", crudo)) >= 6:
            break  # ya hay de sobra para quedarse con las primeras frases
    limpio = limpiar_respuesta(crudo)
    if DEBUG and not limpio:
        print("[debug] el modelo escribió (vacío tras limpiar):", repr(crudo))
    return limpio


# -------------------------
# IA TEXTO (modelo local, sin Ollama)
# -------------------------
def ask_local_model(question, chat_history):
    # Memoria núcleo: mientras quepan, todos los recuerdos entran al prompt
    recuerdos = recuerdos_para_prompt(question)

    sistema = PERSONALIDAD + (
        f"\n\nFecha y hora actual: {ahora_texto()}. "
        "Saluda según la hora: buenos días, buenas tardes o buenas noches."
    )
    if recuerdos:
        lista = "\n".join(f"- {r}" for r in recuerdos)
        sistema += (
            "\n\nLo que sabes del usuario (úsalo solo si viene al caso; no lo repitas ni lo menciones "# noqa
            f"si no es relevante a lo que pregunta):\n{lista}"
        )

    # El historial guarda tuplas ("user"/"assistant", texto)
    partes = [f"<|system|>\n{sistema}<|end|>\n"]
    for rol, texto in chat_history[-10:]:
        partes.append(f"<|{rol}|>\n{texto}<|end|>\n")
    partes.append(f"<|user|>\n{question}<|end|>\n<|assistant|>\n")
    prompt = "".join(partes)

    try:
        respuesta = ""
        for temperatura in (0.7, 0.3):  # si la primera sale vacía o en inglés, reintenta más "serio"# noqa
            respuesta = recortar(generar(prompt, max_tokens=150, temperature=temperatura))# noqa
            if respuesta:
                break
            if DEBUG:
                print(f"[debug] respuesta descartada (vacía o en otro idioma) con temperatura {temperatura}")# noqa
        if not respuesta:
            return "Perdón, me distraje. ¿Me lo repites?"
        # Solo se guarda la respuesta ya limpia, para que la basura no contamine los turnos siguientes# noqa
        chat_history.append(("user", question))
        chat_history.append(("assistant", respuesta))
        return respuesta
    except Exception as e:
        print("Error al generar respuesta local:", e)
        return "Tengo problemas para pensar en este momento."


def generar_corto(prompt):
    """Generación breve y sin aleatoriedad, para tareas como extraer datos del mensaje."""# noqa
    return generar(prompt, max_tokens=120, temperature=0.0, paradas_extra=["Mensaje:"])# noqa


def quitar_nova(texto):
    """Quita la palabra 'nova' del inicio ("nova, recuerda que...") para que los módulos entiendan el comando."""# noqa
    return re.sub(r"^\s*nova\b[\s,:;.\-]*", "", texto, flags=re.IGNORECASE).strip()# noqa


# -------------------------
# LOOP PRINCIPAL (texto por ahora)
# -------------------------
if __name__ == "__main__":
    historial = []

    # Reactivan lo que quedó pendiente de sesiones anteriores y arrancan el indexado de archivos# noqa
    inicializar_alarmas(memory, speak)
    inicializar_seguimientos(memory, speak, save_memory)
    iniciar_indice()

    while True:
        pregunta = input("Tú: ")
        if pregunta.lower() in ["salir", "exit"]:
            break

        pregunta = quitar_nova(pregunta)
        if not pregunta:
            speak("Dime.")
            continue

        # El orden importa: los módulos con respuestas pendientes ("sí"/"no") van primero,# noqa
        # y los que abren cosas van de lo más específico (páginas) a lo más general (archivos).# noqa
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

        # Si dijiste algo sobre ti, NOVA ofrece guardarlo (espera tu "sí" o "no")# noqa
        proponer_recuerdos(pregunta, generar_corto, speak)
