"""
Módulo de recuerdos para NOVA.

- Los recuerdos se guardan en recuerdos.json, así sobreviven aunque cierres el programa.
- En cada pregunta, buscar_recuerdos() devuelve SOLO los que tienen que ver con lo que
  dijiste. Así NOVA no te repite todo cada vez (el problema de la primera versión, que
  mandaba toda la memoria al modelo en cada pregunta).

Comandos:
  Guardar:  "recuerda que mi color favorito es el rojo"
  Listar:   "qué recuerdas" / "qué sabes de mí"
  Olvidar:  "olvida el recuerdo 2"  /  "olvida que mi color favorito es el rojo"
"""

import re
import json
import unicodedata
from datetime import datetime
from pathlib import Path

from nova_json import cargar_json, guardar_json

BASE_DIR = Path(__file__).resolve().parent
RECUERDOS_FILE = BASE_DIR / "recuerdos.json"
MEMORY_VIEJA = BASE_DIR / "memory.json"

PATRON_RECORDAR = re.compile(r"^(?:recuerda|acuerdate|memoriza)\s+que\s+(.+)$")
PATRON_OLVIDAR_NUM = re.compile(r"^(?:olvida|borra|elimina)\s+(?:el\s+)?recuerdo\s+(?:numero\s+)?(\d+)")
PATRON_OLVIDAR_TEXTO = re.compile(r"^(?:olvida|borra|olvidate)\s+(?:de\s+)?que\s+(.+)$")
FRASES_LISTAR = ("que recuerdas", "que sabes de mi", "que te he dicho")

AFIRMATIVAS = {"si", "dale", "claro", "ok", "va", "guardalo", "adelante", "por favor"}
NEGATIVAS = {"no", "nel", "cancela", "olvidalo"}

# Memoria "núcleo": mientras tus recuerdos quepan en este tamaño, TODOS entran al prompt
# (así no dependen de que preguntes con las mismas palabras). ~1200 caracteres son unos 15-20 datos.
LIMITE_CHARS = 1200

# Mensajes que hablan del usuario (candidatos a guardar solos) y que no son preguntas
PATRON_PRIMERA_PERSONA = re.compile(r"\b(mi|mis|me|soy|tengo|vivo|trabajo|estudio|prefiero|odio|amo|quiero|llamo)\b")
INTERROGATIVOS = ("que", "como", "cual", "cuales", "cuando", "donde", "quien", "quienes", "cuanto", "por que", "para que")

_pendiente_hechos = None   # hechos detectados que esperan tu "sí" o "no"

# Palabras que no sirven para decidir si un recuerdo "viene al caso"
STOP = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al", "que", "es", "en",
    "mi", "mis", "tu", "tus", "su", "sus", "me", "te", "se", "lo", "le", "y", "o", "a", "con",
    "por", "para", "como", "cual", "cuales", "donde", "cuando", "quien", "soy", "eres", "tengo",
    "tiene", "yo", "si", "no", "muy", "mas", "hay", "esta", "estoy", "son",
}


def _normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


def _tokens(texto):
    """Palabras clave de un texto, recortadas a 5 letras para que 'favorito' y 'favorita' coincidan."""
    palabras = re.findall(r"[a-z0-9]+", _normalizar(texto))
    return {p[:5] for p in palabras if p not in STOP and len(p) >= 3}


# -------------------------
# GUARDAR / CARGAR
# -------------------------
def _guardar(recuerdos):
    # Escritura segura: nunca deja recuerdos.json a medias (ver nova_json.py)
    guardar_json(RECUERDOS_FILE, recuerdos)


def _cargar():
    if RECUERDOS_FILE.exists():
        # Si el archivo está dañado, se aparta y NOVA sigue sin cerrarse
        return cargar_json(RECUERDOS_FILE, [])

    # Primera vez: copia los recuerdos sueltos que ya tuvieras en memory.json
    recuerdos = []
    if MEMORY_VIEJA.exists():
        try:
            with open(MEMORY_VIEJA, "r", encoding="utf-8") as f:
                viejos = json.load(f).get("recuerdos", [])
            recuerdos = [{"texto": t, "creado": datetime.now().isoformat()} for t in viejos if isinstance(t, str)]
        except (OSError, ValueError):
            pass
    if recuerdos:
        _guardar(recuerdos)
    return recuerdos


# -------------------------
# BÚSQUEDA DE RECUERDOS RELEVANTES (esto es lo que se manda al modelo)
# -------------------------
def buscar_recuerdos(pregunta, maximo=3):
    """Devuelve los textos de los recuerdos que tienen que ver con la pregunta (puede ser ninguno)."""
    tokens_pregunta = _tokens(pregunta)
    if not tokens_pregunta:
        return []

    encontrados = []
    for r in _cargar():
        tokens_recuerdo = _tokens(r["texto"])
        if not tokens_recuerdo:
            continue
        coincidencias = len(tokens_pregunta & tokens_recuerdo)
        # Recuerdos largos piden 2 coincidencias, para que "color del cielo" no active "color favorito"
        necesarias = 2 if len(tokens_recuerdo) >= 3 else 1
        if coincidencias >= necesarias:
            encontrados.append((coincidencias, r["texto"]))

    encontrados.sort(key=lambda x: -x[0])
    return [texto for _, texto in encontrados[:maximo]]


def recuerdos_para_prompt(pregunta, limite=LIMITE_CHARS):
    """
    Los recuerdos que se le mandan al modelo (idea de la "memoria núcleo" de Letta/MemGPT):
    si todos caben en `limite` caracteres, entran todos; así no se pierden por preguntar con
    otras palabras. Si ya son demasiados, entran primero los que coinciden con la pregunta
    y luego los más recientes hasta llenar el límite.
    """
    textos = [r["texto"] for r in _cargar()]
    if sum(len(t) + 3 for t in textos) <= limite:
        return textos

    resultado = buscar_recuerdos(pregunta, maximo=5)
    usado = sum(len(t) + 3 for t in resultado)
    for t in reversed(textos):  # los más nuevos primero
        if t in resultado:
            continue
        if usado + len(t) + 3 > limite:
            break
        resultado.append(t)
        usado += len(t) + 3
    return resultado


PROMPT_EXTRAER = """Extrae datos personales duraderos del usuario (nombre, gustos, familia, trabajo, proyectos, preferencias) a partir de su mensaje. Responde SOLO con una lista JSON de frases cortas. Si el mensaje no contiene datos personales duraderos, responde [].

Mensaje: "me llamo Ana y vivo en Lima"
Respuesta: ["El usuario se llama Ana", "El usuario vive en Lima"]

Mensaje: "mi comida favorita es el sushi"
Respuesta: ["La comida favorita del usuario es el sushi"]

Mensaje: "hola cómo estás"
Respuesta: []

Mensaje: "abre youtube"
Respuesta: []

Mensaje: "hoy estoy cansado"
Respuesta: []

Mensaje: "{mensaje}"
Respuesta:"""


def _ya_se_sabe(hecho, recuerdos):
    tokens = _tokens(hecho)
    if not tokens:
        return True
    for r in recuerdos:
        existentes = _tokens(r["texto"])
        if existentes and (tokens <= existentes or existentes <= tokens):
            return True
    return False


def proponer_recuerdos(mensaje, generar_fn, speak_fn):
    """
    Idea de Mem0: sacar datos de la conversación por cuenta propia. Si lo que dijiste habla
    de ti, le pide al modelo (generar_fn) que extraiga los datos, y te pregunta si los guarda.
    Solo corre en mensajes que parecen hablar de ti, para no gastar tiempo del modelo de más.
    Regresa True si hizo una pregunta.
    """
    global _pendiente_hechos
    texto = _normalizar(mensaje)
    if len(texto.split()) < 3 or not PATRON_PRIMERA_PERSONA.search(texto):
        return False
    if "?" in mensaje or texto.startswith(INTERROGATIVOS):
        return False

    try:
        bruto = generar_fn(PROMPT_EXTRAER.replace("{mensaje}", mensaje.replace('"', "'")))
        coincidencia = re.search(r"\[.*?\]", bruto, re.DOTALL)
        hechos = json.loads(coincidencia.group(0)) if coincidencia else []
    except Exception as e:
        print("No pude extraer datos del mensaje:", e)
        return False

    recuerdos = _cargar()
    nuevos = []
    for h in hechos if isinstance(hechos, list) else []:
        if isinstance(h, str) and 3 <= len(h) <= 150 and not _ya_se_sabe(h, recuerdos + [{"texto": n} for n in nuevos]):
            nuevos.append(h.strip())
    if not nuevos:
        return False

    _pendiente_hechos = nuevos[:3]
    speak_fn("¿Guardo esto en mis recuerdos? " + ". ".join(_pendiente_hechos) + ".")
    return True


# -------------------------
# COMANDOS DE VOZ
# -------------------------
def memoria_system(command, speak_fn):
    """Regresa True si el comando era sobre recuerdos; False si debe seguir al resto de NOVA."""
    global _pendiente_hechos
    original = command.strip()
    cmd = _normalizar(original)

    # 0) ¿Es respuesta a "¿Guardo esto en mis recuerdos?"
    if _pendiente_hechos is not None:
        hechos, _pendiente_hechos = _pendiente_hechos, None
        palabras = cmd.split()
        if palabras and (palabras[0] in AFIRMATIVAS or cmd in AFIRMATIVAS):
            recuerdos = _cargar()
            for h in hechos:
                recuerdos.append({"texto": h, "creado": datetime.now().isoformat()})
            _guardar(recuerdos)
            speak_fn("Guardado.")
            return True
        if any(p in NEGATIVAS for p in palabras[:2]):
            speak_fn("Está bien, no lo guardo.")
            return True
        # Si dijo otra cosa, se descarta y el comando sigue su camino normal

    # 1) Guardar
    match = PATRON_RECORDAR.match(cmd)
    if match:
        # Se guarda el texto original (con acentos y mayúsculas), no el normalizado
        partes = re.split(r"\bque\b", original, maxsplit=1, flags=re.IGNORECASE)
        texto = partes[1].strip() if len(partes) > 1 else match.group(1)
        recuerdos = _cargar()
        if any(_normalizar(r["texto"]) == _normalizar(texto) for r in recuerdos):
            speak_fn("Eso ya lo tenía anotado.")
            return True
        recuerdos.append({"texto": texto, "creado": datetime.now().isoformat()})
        _guardar(recuerdos)
        speak_fn("Lo recordaré.")
        return True

    # 2) Listar
    if any(f in cmd for f in FRASES_LISTAR):
        recuerdos = _cargar()
        if not recuerdos:
            speak_fn("Todavía no me has pedido recordar nada.")
        else:
            partes = [f"{i}, {r['texto']}" for i, r in enumerate(recuerdos[:10], start=1)]
            n = len(recuerdos)
            speak_fn(f"Recuerdo {n} {'cosa' if n == 1 else 'cosas'}. " + ". ".join(partes))
        return True

    # 3) Olvidar por número
    match = PATRON_OLVIDAR_NUM.match(cmd)
    if match:
        numero = int(match.group(1))
        recuerdos = _cargar()
        if 1 <= numero <= len(recuerdos):
            quitado = recuerdos.pop(numero - 1)
            _guardar(recuerdos)
            speak_fn(f"Olvidé: {quitado['texto']}")
        else:
            speak_fn(f"No tengo un recuerdo con el número {numero}.")
        return True

    # 4) Olvidar por contenido: "olvida que mi color favorito es el rojo"
    match = PATRON_OLVIDAR_TEXTO.match(cmd)
    if match:
        buscados = _tokens(match.group(1))
        recuerdos = _cargar()
        quedan = [r for r in recuerdos if not (buscados and buscados <= _tokens(r["texto"]))]
        olvidados = len(recuerdos) - len(quedan)
        if olvidados:
            _guardar(quedan)
            speak_fn("Listo, lo olvidé." if olvidados == 1 else f"Listo, olvidé {olvidados} cosas.")
        else:
            speak_fn("No encontré eso en mis recuerdos.")
        return True

    return False