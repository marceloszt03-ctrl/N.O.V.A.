"""
Módulo de seguimientos y recordatorios para NOVA.

Formas de usarlo:
1. En X tiempo:  "avísame en 20 minutos"  /  "recuérdame en media hora que saque la ropa"
                 "pregúntame en 1 hora cómo me fue"  /  "recuérdame en dos horas y media..."
2. A una hora:   "recuérdame a las 5 de la tarde que llame a mi mamá"
3. Sin tiempo:   "recuérdame que compre leche" -> NOVA pregunta "¿cuándo?" y tú
                 contestas "en 10 minutos" o "a las 6".
4. Por detección: si dices algo que suene riesgoso ("voy a manejar sin dormir"),
   NOVA te contesta normal y DESPUÉS ofrece preguntarte cómo te fue
   (ofrecer_seguimiento(), lo llama el núcleo).

Los pendientes se guardan en memory.json (clave "seguimientos") para que
sobrevivan si cierras y vuelves a abrir NOVA.
"""

import re
import uuid
from datetime import datetime, timedelta

from nova_alarmas_claude import scheduler, _leer_hora  # mismo scheduler y lector de horas
from nova_util_claude import normalizar, es_afirmativo, es_negativo

FRASES_RIESGO = [
    "voy a probar", "por primera vez", "nunca lo he", "sin dormir",
    "no he comido", "no he dormido", "voy a manejar", "voy a soldar",
    "voy a cortar", "voy a correr", "voy a nadar", "voy a viajar",
    "tengo examen", "tengo una entrevista", "voy al doctor", "voy al medico",
]

PATRON_DISPARADOR = re.compile(r"\b(avisame|preguntame|recuerdame|seguimiento)\b")

NUMEROS = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "quince": 15,
    "veinte": 20, "treinta": 30, "cuarenta": 40, "cuarenta y cinco": 45,
    "media": 0.5,
}
_NUM = r"\d+|" + "|".join(sorted((re.escape(k) for k in NUMEROS), key=len, reverse=True))
# "en 20 minutos", "en una hora", "en media hora", "en dos horas y media", "en 1 hora y 15 minutos"
PATRON_TIEMPO = re.compile(
    rf"\ben\s+(?P<n>{_NUM})\s*(?P<u>minutos?|mins?|horas?|segundos?)"
    rf"(?:\s+y\s+(?:(?P<media>media)|(?P<n2>{_NUM})\s*(?:minutos?|mins?)))?\b")
# "a las 5", "a la 1", "a las 7:30 pm"
PATRON_A_LAS = re.compile(r"\ba\s+las?\s+\d")

# Palabras de enlace que sobran alrededor del recordatorio ("...que saque la ropa")
RELLENO = re.compile(
    r"^(?:[,.\s]|que\b|de\b|para que\b|por favor\b|a\b|nova\b)+|(?:[,.\s]|por favor)+$")

MINUTOS_POR_DEFECTO = 30
MENSAJE_AVISO = "Oye, ¿todo salió bien? Solo paso a confirmar."

# Estado entre un mensaje y el siguiente
_oferta_pendiente = None      # minutos ofrecidos tras una frase de riesgo
_recordatorio_sin_hora = None  # texto que el usuario quiere recordar, esperando el "cuándo"


# -------------------------
# ENTENDER EL TIEMPO
# -------------------------
def _numero(texto):
    return NUMEROS[texto] if texto in NUMEROS else int(texto)


def _minutos(match):
    """Minutos totales de un PATRON_TIEMPO (sobre texto normalizado)."""
    n = _numero(match.group("n"))
    unidad = match.group("u")
    if unidad.startswith("hora"):
        total = n * 60
        if match.group("media"):
            total += 30
        elif match.group("n2"):
            total += _numero(match.group("n2"))
    elif unidad.startswith("seg"):
        total = n / 60
    else:
        total = n
    return round(total)


def _cuando_a_las(cmd):
    """datetime de "a las 5 de la tarde" (hoy, o mañana si ya pasó)."""
    hm = _leer_hora(cmd)
    if hm is None or hm[0] > 23 or hm[1] > 59:
        return None
    ahora = datetime.now()
    cuando = ahora.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    sin_de_la_manana = cmd.replace("de la manana", "")
    if re.search(r"\bmanana\b", sin_de_la_manana) or cuando <= ahora:
        cuando += timedelta(days=1)
    return cuando


def _leer_cuando(cmd):
    """(datetime, match_o_None) del momento pedido, o (None, None)."""
    match = PATRON_TIEMPO.search(cmd)
    if match:
        return datetime.now() + timedelta(minutes=_minutos(match)), match
    if PATRON_A_LAS.search(cmd):
        cuando = _cuando_a_las(cmd)
        if cuando:
            return cuando, None
    return None, None


def _duracion_texto(minutos):
    if minutos < 60:
        return "1 minuto" if minutos == 1 else f"{minutos} minutos"
    h, m = divmod(minutos, 60)
    texto = "1 hora" if h == 1 else f"{h} horas"
    if m == 30:
        return texto + " y media"
    return texto + (f" y {m} minutos" if m else "")


def _cuando_texto(cuando):
    minutos = round((cuando - datetime.now()).total_seconds() / 60)
    if minutos <= 180:
        return f"en {_duracion_texto(max(minutos, 1))}"
    dia = "mañana " if cuando.date() > datetime.now().date() else ""
    return f"{dia}a las {cuando:%H:%M}"


def _texto_recordatorio(command, cmd):
    """Lo que el usuario pidió recordar, del texto en minúsculas (con acentos):
    "avísame en 20 min que saque la ropa" -> "saque la ropa"."""
    texto = command.lower()
    # Se borran las partes de tiempo y los verbos disparadores; se trabaja
    # sobre el texto con acentos para que la voz los pronuncie bien.
    texto = re.sub(r"\b(av[ií]same|preg[uú]ntame|recu[eé]rdame|seguimiento)\b", " ", texto)
    texto = re.sub(rf"\ben\s+(?:{_NUM})\s*(?:minutos?|mins?|horas?|segundos?)"
                   rf"(?:\s+y\s+(?:media|(?:{_NUM})\s*(?:minutos?|mins?)))?\b", " ", texto)
    texto = re.sub(r"\ba\s+las?\s+\d{1,2}(?:\s*[:.]\s*\d{2})?"
                   r"(?:\s*(?:[ap]\.?\s?m\.?|de la (?:mañana|manana|tarde|noche|madrugada)"
                   r"|y media|y cuarto|menos cuarto))*", " ", texto)
    texto = re.sub(r"\b(?:para\s+)?(?:pasado\s+)?ma[nñ]ana\b(?!\s+de)", " ", texto) \
        if not re.search(r"de la ma[nñ]ana", texto) else texto
    texto = RELLENO.sub("", " ".join(texto.split()))
    return texto or None


def _mensaje(command, texto):
    if texto and re.search(r"preg[uú]nt", command.lower()):
        # "pregúntame cómo me fue" -> NOVA pregunta "¿cómo te fue?"
        cambios = {"me": "te", "mi": "tu", "mis": "tus"}
        pregunta = re.sub(r"\b(me|mi|mis)\b", lambda m: cambios[m.group(1)], texto)
        return f"¿{pregunta.strip('¿?')}?"
    return f"Te recuerdo: {texto}" if texto else MENSAJE_AVISO


# -------------------------
# PROGRAMAR
# -------------------------
def _crear_aviso(speak_fn, memory, save_memory_fn, id_, mensaje=MENSAJE_AVISO):
    def aviso():
        speak_fn(mensaje)
        memory["seguimientos"] = [s for s in memory.get("seguimientos", []) if s["id"] != id_]
        save_memory_fn(memory)
    return aviso


def _programar(cuando, speak_fn, memory, save_memory_fn, mensaje=MENSAJE_AVISO):
    """`cuando` puede ser un datetime o una cantidad de minutos."""
    if not isinstance(cuando, datetime):
        cuando = datetime.now() + timedelta(minutes=cuando)
    id_ = f"seguimiento_{uuid.uuid4().hex[:8]}"
    scheduler.add_job(_crear_aviso(speak_fn, memory, save_memory_fn, id_, mensaje),
                      "date", run_date=cuando, id=id_)
    memory.setdefault("seguimientos", []).append(
        {"id": id_, "cuando": cuando.isoformat(), "mensaje": mensaje})
    save_memory_fn(memory)


def inicializar_seguimientos(memory, speak_fn, save_memory_fn):
    """Llama esto una vez al arrancar. Reprograma los pendientes que aún no vencen
    y avisa de los que vencieron mientras NOVA estaba cerrada."""
    vigentes, perdidos = [], []
    for s in memory.get("seguimientos", []):
        try:
            cuando = datetime.fromisoformat(s["cuando"])
        except (KeyError, ValueError):
            continue
        mensaje = s.get("mensaje", MENSAJE_AVISO)
        if cuando > datetime.now():
            scheduler.add_job(_crear_aviso(speak_fn, memory, save_memory_fn, s["id"], mensaje),
                              "date", run_date=cuando, id=s["id"], replace_existing=True)
            vigentes.append(s)
        elif mensaje != MENSAJE_AVISO:
            perdidos.append(f"{mensaje} (era para las {cuando:%H:%M} del {cuando:%d/%m})")
    memory["seguimientos"] = vigentes
    save_memory_fn(memory)
    if perdidos:
        speak_fn("Mientras estaba apagada se pasaron estos recordatorios: " + "; ".join(perdidos))


def _listar(memory, speak_fn):
    pendientes = sorted(memory.get("seguimientos", []), key=lambda s: s["cuando"])
    if not pendientes:
        speak_fn("No tienes recordatorios pendientes.")
        return
    partes = []
    for s in pendientes[:8]:
        cuando = datetime.fromisoformat(s["cuando"])
        texto = s.get("mensaje", MENSAJE_AVISO).replace("Te recuerdo: ", "").rstrip(".")
        partes.append(f"{_cuando_texto(cuando)}, {texto}")
    n = len(pendientes)
    speak_fn(f"Tienes {n} {'recordatorio' if n == 1 else 'recordatorios'}. " + ". ".join(partes))


def _cancelar_todos(memory, save_memory_fn, speak_fn):
    pendientes = memory.get("seguimientos", [])
    for s in pendientes:
        if scheduler.get_job(s["id"]):
            scheduler.remove_job(s["id"])
    memory["seguimientos"] = []
    save_memory_fn(memory)
    speak_fn("Listo, cancelé todos los recordatorios." if pendientes
             else "No tenías recordatorios pendientes.")


# -------------------------
# FUNCIÓN PRINCIPAL
# -------------------------
def seguimiento_system(command, memory, save_memory_fn, speak_fn):
    """Regresa True si el comando se manejó aquí; False si debe seguir al resto de NOVA."""
    global _oferta_pendiente, _recordatorio_sin_hora
    cmd = normalizar(command)

    # 1) Respuesta a "¿quieres que te pregunte en 30 minutos cómo te fue?"
    if _oferta_pendiente is not None:
        minutos, _oferta_pendiente = _oferta_pendiente, None
        if es_afirmativo(cmd):
            _programar(minutos, speak_fn, memory, save_memory_fn)
            speak_fn(f"Listo, te pregunto en {_duracion_texto(minutos)}.")
            return True
        if es_negativo(cmd):
            speak_fn("Está bien. Cuídate.")
            return True
        # Si dijo otra cosa, se cancela la oferta y el comando sigue su camino normal

    # 2) Respuesta a "¿cuándo te lo recuerdo?"
    if _recordatorio_sin_hora is not None:
        texto, _recordatorio_sin_hora = _recordatorio_sin_hora, None
        cuando, _ = _leer_cuando(cmd)
        if cuando:
            _programar(cuando, speak_fn, memory, save_memory_fn, f"Te recuerdo: {texto}")
            speak_fn(f"Hecho, te lo recuerdo {_cuando_texto(cuando)}.")
            return True
        if es_negativo(cmd):
            speak_fn("Va, no lo programo.")
            return True

    # 3) Listar / cancelar recordatorios
    if re.search(r"\brecordatorios\b", cmd):
        if re.search(r"\b(cancela|borra|quita|elimina)\w*\b", cmd):
            _cancelar_todos(memory, save_memory_fn, speak_fn)
        else:
            _listar(memory, speak_fn)
        return True

    # 4) Petición directa: "avísame en 20 minutos" / "recuérdame a las 5 que..."
    if PATRON_DISPARADOR.search(cmd):
        cuando, match = _leer_cuando(cmd)
        texto = _texto_recordatorio(command, cmd)
        if cuando is None:
            if texto and re.search(r"\brecuerdame\b", cmd):
                _recordatorio_sin_hora = texto
                speak_fn("¿Cuándo te lo recuerdo? Por ejemplo: en 10 minutos, o a las 6.")
                return True
            return False
        if match is not None and _minutos(match) < 1:
            speak_fn("Dime un tiempo de al menos un minuto.")
            return True
        _programar(cuando, speak_fn, memory, save_memory_fn, _mensaje(command, texto))
        speak_fn(f"Hecho, te aviso {_cuando_texto(cuando)}" + (f": {texto}." if texto else "."))
        return True

    return False


def ofrecer_seguimiento(command, speak_fn):
    """Si el mensaje suena riesgoso, ofrece preguntar después cómo le fue.
    El núcleo lo llama DESPUÉS de que el modelo contestó (antes NOVA solo
    ofrecía el seguimiento y nunca contestaba lo que le dijiste).
    Regresa True si hizo la oferta."""
    global _oferta_pendiente
    cmd = normalizar(command)
    if any(normalizar(frase) in cmd for frase in FRASES_RIESGO):
        _oferta_pendiente = MINUTOS_POR_DEFECTO
        speak_fn(f"¿Quieres que te pregunte en {MINUTOS_POR_DEFECTO} minutos cómo te fue?")
        return True
    return False
