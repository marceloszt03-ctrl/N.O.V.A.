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


def es_comando_de_alarma(command):
    command = command.lower()
    return "alarma" in command or ("despiert" in command and "a las" in command)# noqa


def alarm_system(command, memory, save_memory_fn, speak_fn):
    """
    Revisa si el comando es para poner una alarma. Si sí, la programa
    y la guarda; regresa True para que run() sepa que ya se manejó.
    Si no es un comando de alarma, regresa False.
    """
    command = command.lower()

    if not es_comando_de_alarma(command):
        return False

    match = PATRON_HORA.search(command)
    if not match:
        speak_fn("No entendí la hora, dime algo como: alarma a las 7 y media")
        return True

    hora = int(match.group(1))
    minuto = int(match.group(2)) if match.group(2) else 0

    if "y media" in command:
        minuto = 30

    if hora > 23 or minuto > 59:
        speak_fn("Esa hora no es válida")
        return True

    mensaje = "Buenos días, es hora de levantarte" if "despiert" in command else f"Alarma de las {hora}:{minuto:02d}"# noqa

    _programar_alarma(hora, minuto, mensaje, speak_fn)
    _agregar_alarma_a_memoria(memory, save_memory_fn, hora, minuto, mensaje)

    speak_fn(f"Listo, alarma puesta para las {hora} con {minuto:02d}, todos los días")# noqa
    return True
