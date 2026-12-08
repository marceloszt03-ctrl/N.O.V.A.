"""
Módulo de seguimientos para NOVA.

Dos formas de activarlo:
1. Directa:  "avísame en 20 minutos"  /  "pregúntame en 1 hora cómo me fue"
2. Por detección: si dices algo que suene riesgoso (lista FRASES_RIESGO),
   NOVA ofrece un seguimiento y, si dices que sí, lo programa.

Los seguimientos pendientes se guardan en memory.json (clave "seguimientos")
para que sobrevivan si cierras y vuelves a abrir NOVA.
"""

import re
import uuid
from datetime import datetime, timedelta

from nova_alarmas_copia import scheduler  # reutiliza el mismo scheduler de las alarmas# noqa

FRASES_RIESGO = [
    "voy a probar",
    "por primera vez",
    "nunca lo he",
    "sin dormir",
    "no he comido",
    "no he dormido",
    "voy a manejar",
    "voy a soldar",
    "voy a cortar",
]

DISPARADORES = ["avísame", "avisame", "pregúntame", "preguntame", "recuérdame", "recuerdame", "seguimiento"]# noqa
AFIRMATIVAS = ["si", "sí", "dale", "claro", "ok", "va", "órale", "orale", "por favor", "hazlo"]# noqa

# Acepta "en 20 minutos", "en 1 hora", "en una hora", "en un minuto", "en media hora"# noqa
PATRON_TIEMPO = re.compile(r"\ben (\d+|una?|media)\s*(minutos?|min|horas?)\b")# noqa
# Palabras de enlace que sobran alrededor del recordatorio ("...que saque la ropa")# noqa
RELLENO = re.compile(r"^(?:[,.\s]|que\b|de\b|para que\b|por favor\b|a\b)+|(?:[,.\s]|por favor)+$")# noqa

MINUTOS_POR_DEFECTO = 30
MENSAJE_AVISO = "Oye, ¿todo salió bien? Solo paso a confirmar."

# Guarda la oferta pendiente entre un mensaje y el siguiente (esperando tu "sí"/"no")# noqa
_oferta_pendiente = None


def _minutos(match):
    cantidad = match.group(1)
    if cantidad == "media":
        cantidad = 0.5
    elif cantidad in ("un", "una"):
        cantidad = 1
    else:
        cantidad = int(cantidad)
    return round(cantidad * 60) if match.group(2).startswith("hora") else int(cantidad)# noqa


def _texto_recordatorio(command, match):
    """Lo que el usuario pidió recordar: "avísame en 20 min que saque la ropa" -> "saque la ropa"."""# noqa
    resto = command[:match.start()] + " " + command[match.end():]
    for d in DISPARADORES:
        resto = resto.replace(d, " ")
    resto = RELLENO.sub("", " ".join(resto.split()))
    return resto or None


def _crear_aviso(speak_fn, memory, save_memory_fn, id_, mensaje=MENSAJE_AVISO):
    def aviso():
        speak_fn(mensaje)
        memory["seguimientos"] = [s for s in memory.get("seguimientos", []) if s["id"] != id_]# noqa
        save_memory_fn(memory)
    return aviso


def _programar(minutos, speak_fn, memory, save_memory_fn,
               mensaje=MENSAJE_AVISO):
    id_ = f"seguimiento_{uuid.uuid4().hex[:8]}"
    cuando = datetime.now() + timedelta(minutes=minutos)

    scheduler.add_job(
        _crear_aviso(speak_fn, memory, save_memory_fn, id_, mensaje),
        "date",
        run_date=cuando,
        id=id_,
    )

    memory.setdefault("seguimientos", []).append(
        {"id": id_, "cuando": cuando.isoformat(), "mensaje": mensaje})
    save_memory_fn(memory)


def inicializar_seguimientos(memory, speak_fn, save_memory_fn):
    """Llama esto una vez al arrancar. Reprograma los pendientes que aún no vencen# noqa
    y avisa de los que vencieron mientras NOVA estaba cerrada (antes se perdían sin decir nada)."""# noqa
    vigentes, perdidos = [], []
    for s in memory.get("seguimientos", []):
        cuando = datetime.fromisoformat(s["cuando"])
        mensaje = s.get("mensaje", MENSAJE_AVISO)  # los guardados antes no tienen mensaje# noqa
        if cuando > datetime.now():
            scheduler.add_job(
                _crear_aviso(speak_fn, memory, save_memory_fn, s["id"], mensaje),# noqa
                "date",
                run_date=cuando,
                id=s["id"],
                replace_existing=True,
            )
            vigentes.append(s)
        elif mensaje != MENSAJE_AVISO:
            perdidos.append(f"{mensaje} (era para las {cuando:%H:%M} del {cuando:%d/%m})")# noqa
    memory["seguimientos"] = vigentes
    save_memory_fn(memory)
    if perdidos:
        speak_fn("Mientras estaba apagada se pasaron estos recordatorios: " + "; ".join(perdidos))# noqa


def seguimiento_system(command, memory, save_memory_fn, speak_fn):
    """Regresa True si el comando se manejó aquí; False si debe seguir al resto de NOVA."""# noqa
    global _oferta_pendiente
    command = command.lower().strip()

    # 1) Respuesta a una oferta anterior
    if _oferta_pendiente is not None:
        minutos = _oferta_pendiente
        _oferta_pendiente = None
        if any(command == a or command.startswith(a + " ") for a in AFIRMATIVAS):# noqa
            _programar(minutos, speak_fn, memory, save_memory_fn)
            speak_fn(f"Listo, te pregunto en {minutos} minutos.")
            return True
        # Si dijo otra cosa, se cancela la oferta y el comando sigue su camino normal# noqa

    # 2) Petición directa: "avísame en 20 minutos"
    if any(d in command for d in DISPARADORES):
        match = PATRON_TIEMPO.search(command)
        if match:
            minutos = _minutos(match)
            if minutos < 1:
                speak_fn("Dime un tiempo de al menos un minuto.")
                return True
            texto = _texto_recordatorio(command, match)
            if texto and re.search(r"preg[uú]nt", command):
                # "pregúntame cómo me fue" -> NOVA pregunta "¿cómo te fue?"
                pregunta = re.sub(r"\b(me|mi|mis)\b", lambda m: {"me": "te", "mi": "tu", "mis": "tus"}[m.group(1)], texto)# noqa
                mensaje = f"¿{pregunta.rstrip('?')}?"
            else:
                mensaje = f"Te recuerdo: {texto}" if texto else MENSAJE_AVISO
            _programar(minutos, speak_fn, memory, save_memory_fn, mensaje)
            cuando = "1 minuto" if minutos == 1 else f"{minutos} minutos"
            speak_fn(f"Hecho, te aviso en {cuando}" + (f": {texto}." if texto else "."))# noqa
            return True

    # 3) Detección de frases de riesgo -> ofrecer seguimiento
    if any(frase in command for frase in FRASES_RIESGO):
        _oferta_pendiente = MINUTOS_POR_DEFECTO
        speak_fn(f"Entendido. ¿Quieres que te pregunte en {MINUTOS_POR_DEFECTO} minutos cómo te fue?")# noqa
        return True

    return False
