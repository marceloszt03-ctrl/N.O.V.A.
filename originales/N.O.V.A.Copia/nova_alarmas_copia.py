"""
Módulo de alarmas para NOVA.

- Se pueden poner por voz: "nova pon una alarma a las 7" / "nova alarma a las 7:30"# noqa
- Se guardan en memory.json (clave "alarmas"), así sobreviven si cierras y
  vuelves a abrir el programa.
- Son diarias (suenan todos los días a esa hora) porque son para despertarte
  y para recordatorios recurrentes. Si luego quieres alarmas de una sola vez,
  se puede agregar aparte.
"""

import re
from apscheduler.schedulers.background import BackgroundScheduler

# El scheduler corre en segundo plano, sin bloquear el resto de NOVA
# (tu loop de escuchar/hablar sigue funcionando normal).
scheduler = BackgroundScheduler()
scheduler.start()


# -------------------------
# GUARDAR / CARGAR ALARMAS
# -------------------------
def _guardar_alarmas(memory, save_memory_fn):
    save_memory_fn(memory)


def _agregar_alarma_a_memoria(memory, save_memory_fn, hora, minuto, mensaje):
    if "alarmas" not in memory:
        memory["alarmas"] = []
    # Una sola alarma por hora: si ya había una a esa hora, se reemplaza (antes se duplicaba)# noqa
    memory["alarmas"] = [a for a in memory["alarmas"] if (a["hora"], a["minuto"]) != (hora, minuto)]# noqa
    memory["alarmas"].append({
        "hora": hora,
        "minuto": minuto,
        "mensaje": mensaje
    })
    _guardar_alarmas(memory, save_memory_fn)


# -------------------------
# PROGRAMAR UNA ALARMA
# -------------------------
def _programar_alarma(hora, minuto, mensaje, speak_fn):
    """
    Le dice al scheduler: todos los días a esta hora:minuto, ejecuta
    speak_fn(mensaje). id único por hora/minuto para no duplicar si
    se recarga el programa.
    """
    scheduler.add_job(
        speak_fn,
        "cron",
        hour=hora,
        minute=minuto,
        args=[mensaje],
        id=f"alarma_{hora}_{minuto}",
        replace_existing=True
    )


def inicializar_alarmas(memory, speak_fn):
    """
    Llama esto UNA vez al arrancar NOVA (en run(), antes del while True).
    Vuelve a programar todas las alarmas que ya estaban guardadas en
    memory.json, para que sigan funcionando aunque hayas cerrado el programa.
    """
    for alarma in memory.get("alarmas", []):
        _programar_alarma(alarma["hora"], alarma["minuto"], alarma["mensaje"], speak_fn)# noqa


# -------------------------
# DETECTAR COMANDO DE VOZ
# -------------------------
# Acepta formatos como: "a las 7", "a las 7:30", "a las 07 30", "las 7 de la mañana"# noqa
PATRON_HORA = re.compile(r"(\d{1,2})[:\s]?(\d{2})?")
PATRON_BORRAR = re.compile(r"\b(quita\w*|borra\w*|elimina\w*|cancela\w*|desactiva\w*)\b")# noqa
PATRON_LISTAR = re.compile(r"\b(que|qu[eé]|cu[aá]les|cuantas|cu[aá]ntas|dime|mis|lista|tengo)\b")# noqa


def es_comando_de_alarma(command):
    command = command.lower()
    return "alarma" in command or (_es_despertar(command) and "a las" in command)# noqa


def _es_despertar(command):
    # Con o sin acento: "despiertame" y "despiértame" (antes solo funcionaba sin acento)# noqa
    return re.search(r"despi[eé]rt", command) is not None


def _leer_hora(command):
    """Saca (hora, minuto) del texto, o None. Entiende "7:30", "7 y media", "7 y cuarto",# noqa
    y "de la tarde/noche" (suma 12 horas)."""
    match = PATRON_HORA.search(command)
    if not match:
        return None
    hora = int(match.group(1))
    minuto = int(match.group(2)) if match.group(2) else 0
    if "y media" in command:
        minuto = 30
    elif "y cuarto" in command:
        minuto = 15
    if ("de la tarde" in command or "de la noche" in command) and 1 <= hora < 12:# noqa
        hora += 12
    return hora, minuto


def _listar(memory, speak_fn):
    alarmas = sorted(memory.get("alarmas", []), key=lambda a: (a["hora"], a["minuto"]))# noqa
    if not alarmas:
        speak_fn("No tienes alarmas puestas.")
        return
    horas = ", ".join(f"{a['hora']}:{a['minuto']:02d}" for a in alarmas)
    n = len(alarmas)
    speak_fn(f"Tienes {n} {'alarma' if n == 1 else 'alarmas'}, todos los días a las: {horas}")# noqa


def _borrar(command, memory, save_memory_fn, speak_fn):
    alarmas = memory.get("alarmas", [])
    if "todas" in command:
        quitar = list(alarmas)
    else:
        hm = _leer_hora(command)
        if hm is None:
            speak_fn("¿Cuál alarma quito? Dime la hora, o di: quita todas las alarmas")# noqa
            return
        quitar = [a for a in alarmas if (a["hora"], a["minuto"]) == hm]
        if not quitar:
            speak_fn(f"No tienes una alarma a las {hm[0]}:{hm[1]:02d}.")
            return
    for a in quitar:
        job_id = f"alarma_{a['hora']}_{a['minuto']}"
        if scheduler.get_job(job_id):
            scheduler.remove_job(job_id)
    memory["alarmas"] = [a for a in alarmas if a not in quitar]
    _guardar_alarmas(memory, save_memory_fn)
    n = len(quitar)
    speak_fn("Listo, quité la alarma." if n == 1 else f"Listo, quité {n} alarmas.")# noqa


def alarm_system(command, memory, save_memory_fn, speak_fn):
    """
    Revisa si el comando es para poner, listar o quitar una alarma. Si sí,
    lo hace y regresa True para que run() sepa que ya se manejó.
    Si no es un comando de alarma, regresa False.
    """
    command = command.lower()

    if not es_comando_de_alarma(command):
        return False

    # Quitar: "quita la alarma de las 7" / "borra todas las alarmas"
    if PATRON_BORRAR.search(command):
        _borrar(command, memory, save_memory_fn, speak_fn)
        return True

    # Listar: "qué alarmas tengo" (sin hora: con hora es para poner una)
    if PATRON_LISTAR.search(command) and not PATRON_HORA.search(command):
        _listar(memory, speak_fn)
        return True

    hm = _leer_hora(command)
    if hm is None:
        speak_fn("No entendí la hora, dime algo como: alarma a las 7 y media")
        return True
    hora, minuto = hm

    if hora > 23 or minuto > 59:
        speak_fn("Esa hora no es válida")
        return True

    mensaje = "Buenos días, es hora de levantarte" if _es_despertar(command) else f"Alarma de las {hora}:{minuto:02d}"# noqa

    _programar_alarma(hora, minuto, mensaje, speak_fn)
    _agregar_alarma_a_memoria(memory, save_memory_fn, hora, minuto, mensaje)

    speak_fn(f"Listo, alarma puesta para las {hora} con {minuto:02d}, todos los días")# noqa
    return True
