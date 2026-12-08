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

from nova_alarmas import scheduler  # reutiliza el mismo scheduler de las alarmas# noqa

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

PATRON_TIEMPO = re.compile(r"en (\d+)\s*(minutos?|min|horas?)")

MINUTOS_POR_DEFECTO = 30
MENSAJE_AVISO = "Oye, ¿todo salió bien? Solo paso a confirmar."

# Guarda la oferta pendiente entre un mensaje y el siguiente (esperando tu "sí"/"no")# noqa
_oferta_pendiente = None


def _crear_aviso(speak_fn, memory, save_memory_fn, id_):
    def aviso():
        speak_fn(MENSAJE_AVISO)
        memory["seguimientos"] = [s for s in memory.get("seguimientos", []) if s["id"] != id_]# noqa
        save_memory_fn(memory)
    return aviso


def _programar(minutos, speak_fn, memory, save_memory_fn):
    id_ = f"seguimiento_{uuid.uuid4().hex[:8]}"
    cuando = datetime.now() + timedelta(minutes=minutos)

    scheduler.add_job(
        _crear_aviso(speak_fn, memory, save_memory_fn, id_),
        "date",
        run_date=cuando,
        id=id_,
    )

    memory.setdefault("seguimientos", []).append({"id": id_, "cuando": cuando.isoformat()})# noqa
    save_memory_fn(memory)


def inicializar_seguimientos(memory, speak_fn, save_memory_fn):
    """Llama esto una vez al arrancar. Reprograma los pendientes que aún no vencen."""# noqa
    vigentes = []
    for s in memory.get("seguimientos", []):
        cuando = datetime.fromisoformat(s["cuando"])
        if cuando > datetime.now():
            scheduler.add_job(
                _crear_aviso(speak_fn, memory, save_memory_fn, s["id"]),
                "date",
                run_date=cuando,
                id=s["id"],
                replace_existing=True,
            )
            vigentes.append(s)
    memory["seguimientos"] = vigentes
    save_memory_fn(memory)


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
            cantidad = int(match.group(1))
            minutos = cantidad * 60 if match.group(2).startswith("hora") else cantidad# noqa
            _programar(minutos, speak_fn, memory, save_memory_fn)
            speak_fn(f"Hecho, te aviso en {minutos} minutos.")
            return True

    # 3) Detección de frases de riesgo -> ofrecer seguimiento
    if any(frase in command for frase in FRASES_RIESGO):
        _oferta_pendiente = MINUTOS_POR_DEFECTO
        speak_fn(f"Entendido. ¿Quieres que te pregunte en {MINUTOS_POR_DEFECTO} minutos cómo te fue?")# noqa
        return True

    return False
