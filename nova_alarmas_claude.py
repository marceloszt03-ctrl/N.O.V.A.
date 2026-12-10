"""
Módulo de alarmas para NOVA.

- Poner:   "pon una alarma a las 7" / "alarma a las 7:30 pm" / "despiértame a las 6 y media"
           "alarma a las 8 menos cuarto" / "alarma a las 10 de la noche"
- Una vez: "alarma para mañana a las 7" / "alarma solo hoy a las 5 de la tarde"
           (sin "mañana"/"hoy"/"una vez" la alarma es diaria, como antes)
- Listar:  "qué alarmas tengo"
- Quitar:  "quita la alarma de las 7" / "borra todas las alarmas"

Se guardan en memory.json (clave "alarmas"), así sobreviven si cierras y
vuelves a abrir el programa.
"""

import re
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler

from nova_util_claude import normalizar

# El scheduler corre en segundo plano, sin bloquear el resto de NOVA.
# (nova_seguimiento_claude lo reutiliza.)
scheduler = BackgroundScheduler()
scheduler.start()


# -------------------------
# GUARDAR / PROGRAMAR
# -------------------------
def _job_id(alarma):
    base = f"alarma_{alarma['hora']}_{alarma['minuto']}"
    return base + (f"_{alarma['fecha']}" if alarma.get("fecha") else "")


def _misma(a, b):
    return (a["hora"], a["minuto"], a.get("fecha")) == (b["hora"], b["minuto"], b.get("fecha"))


def _cuando(alarma):
    return datetime.fromisoformat(alarma["fecha"]).replace(
        hour=alarma["hora"], minute=alarma["minuto"], second=0, microsecond=0)


def _programar_alarma(alarma, speak_fn, memory=None, save_memory_fn=None):
    """Diaria: todos los días a esa hora. De una vez: solo en su fecha, y
    después se borra sola de memory.json."""
    if alarma.get("fecha"):
        def sonar():
            speak_fn(alarma["mensaje"])
            if memory is not None and save_memory_fn is not None:
                memory["alarmas"] = [a for a in memory.get("alarmas", []) if not _misma(a, alarma)]
                save_memory_fn(memory)

        scheduler.add_job(sonar, "date", run_date=_cuando(alarma), id=_job_id(alarma),
                          replace_existing=True)
    else:
        scheduler.add_job(speak_fn, "cron", hour=alarma["hora"], minute=alarma["minuto"],
                          args=[alarma["mensaje"]], id=_job_id(alarma),
                          replace_existing=True)


def inicializar_alarmas(memory, speak_fn, save_memory_fn=None):
    """Llama esto UNA vez al arrancar. Vuelve a programar las alarmas guardadas
    y descarta las de una sola vez que ya pasaron."""
    vigentes = []
    for alarma in memory.get("alarmas", []):
        if alarma.get("fecha") and _cuando(alarma) <= datetime.now():
            continue
        _programar_alarma(alarma, speak_fn, memory, save_memory_fn)
        vigentes.append(alarma)
    if len(vigentes) != len(memory.get("alarmas", [])):
        memory["alarmas"] = vigentes
        if save_memory_fn is not None:
            save_memory_fn(memory)


# -------------------------
# ENTENDER LA HORA
# -------------------------
# Primero busca la hora después de "a las"/"para las" (así "pon 2 alarmas a las 7"
# no toma el 2); si no hay, cualquier número. Acepta "7", "7:30", "7 30", "07.30".
PATRON_HORA_LAS = re.compile(r"\blas?\s+(\d{1,2})(?:(?:\s*[:.]\s*|\s+)(\d{2}))?\b")
PATRON_HORA = re.compile(r"\b(\d{1,2})(?:(?:\s*[:.]\s*|\s+)(\d{2}))?\b")
PATRON_PM = re.compile(r"\bp\.?\s?m\b")
PATRON_AM = re.compile(r"\ba\.?\s?m\b")
PATRON_BORRAR = re.compile(r"\b(quita\w*|borra\w*|elimina\w*|cancela\w*|desactiva\w*|apaga\w*)\b")
PATRON_LISTAR = re.compile(r"\b(que|cuales|cuantas|dime|mis|lista|tengo|ver)\b")


def _es_despertar(cmd):
    return re.search(r"\bdespiert", cmd) is not None


def es_comando_de_alarma(command):
    cmd = normalizar(command)
    return re.search(r"\balarmas?\b", cmd) is not None or (
        _es_despertar(cmd) and re.search(r"\blas?\s+\d", cmd) is not None)


def _leer_hora(command):
    """Saca (hora, minuto) en formato de 24 h, o None."""
    cmd = normalizar(command)
    match = PATRON_HORA_LAS.search(cmd) or PATRON_HORA.search(cmd)
    if not match:
        return None
    hora = int(match.group(1))
    minuto = int(match.group(2)) if match.group(2) else 0

    if "y media" in cmd:
        minuto = 30
    elif "y cuarto" in cmd:
        minuto = 15
    elif "menos cuarto" in cmd:
        hora, minuto = (hora - 1) % 24, 45

    pm = PATRON_PM.search(cmd) or "de la tarde" in cmd or "de la noche" in cmd
    am = PATRON_AM.search(cmd) or "de la manana" in cmd or "de la madrugada" in cmd
    if pm and 1 <= hora < 12:
        hora += 12
    elif ("de la noche" in cmd or am) and hora == 12:
        hora = 0  # "12 de la noche" / "12 a.m." = medianoche
    return hora, minuto


def _leer_fecha(command, hora, minuto):
    """None = diaria. Si no, la fecha (YYYY-MM-DD) en que debe sonar una sola vez."""
    cmd = normalizar(command)
    sin_de_la_manana = cmd.replace("de la manana", "")
    hoy = datetime.now()
    if re.search(r"\bpasado manana\b", sin_de_la_manana):
        return (hoy + timedelta(days=2)).date().isoformat()
    if re.search(r"\bmanana\b", sin_de_la_manana):
        return (hoy + timedelta(days=1)).date().isoformat()
    if re.search(r"\b(hoy|una vez|una sola vez|esta noche|esta tarde)\b", cmd):
        # Si la hora ya pasó hoy, se entiende que es para mañana.
        cuando = hoy.replace(hour=hora, minute=minuto, second=0, microsecond=0)
        if cuando <= hoy:
            cuando += timedelta(days=1)
        return cuando.date().isoformat()
    return None


def _hora_texto(hora, minuto):
    return f"{hora}:{minuto:02d}"


def _dia_texto(fecha):
    hoy = datetime.now().date()
    if fecha == hoy.isoformat():
        return "hoy"
    if fecha == (hoy + timedelta(days=1)).isoformat():
        return "mañana"
    return f"el {fecha[8:10]}/{fecha[5:7]}"


# -------------------------
# LISTAR / BORRAR
# -------------------------
def _listar(memory, speak_fn):
    alarmas = sorted(memory.get("alarmas", []),
                     key=lambda a: (a.get("fecha") or "", a["hora"], a["minuto"]))
    if not alarmas:
        speak_fn("No tienes alarmas puestas.")
        return
    partes = []
    for a in alarmas:
        texto = _hora_texto(a["hora"], a["minuto"])
        partes.append(f"{texto} {_dia_texto(a['fecha'])}" if a.get("fecha")
                      else f"{texto} todos los días")
    n = len(alarmas)
    speak_fn(f"Tienes {n} {'alarma' if n == 1 else 'alarmas'}: " + ", ".join(partes) + ".")


def _borrar(command, memory, save_memory_fn, speak_fn):
    alarmas = memory.get("alarmas", [])
    if not alarmas:
        speak_fn("No tienes alarmas puestas.")
        return
    cmd = normalizar(command)
    if "todas" in cmd:
        quitar = list(alarmas)
    else:
        hm = _leer_hora(cmd)
        if hm is None:
            if len(alarmas) == 1:  # "quita la alarma" y solo hay una
                quitar = list(alarmas)
            else:
                speak_fn("¿Cuál alarma quito? Dime la hora, o di: quita todas las alarmas")
                return
        else:
            quitar = [a for a in alarmas if (a["hora"], a["minuto"]) == hm]
            if not quitar:
                speak_fn(f"No tienes una alarma a las {_hora_texto(*hm)}.")
                return
    for a in quitar:
        if scheduler.get_job(_job_id(a)):
            scheduler.remove_job(_job_id(a))
    memory["alarmas"] = [a for a in alarmas if a not in quitar]
    save_memory_fn(memory)
    n = len(quitar)
    speak_fn("Listo, quité la alarma." if n == 1 else f"Listo, quité {n} alarmas.")


# -------------------------
# FUNCIÓN PRINCIPAL
# -------------------------
def alarm_system(command, memory, save_memory_fn, speak_fn):
    """Regresa True si el comando era de alarmas (poner, listar o quitar)."""
    if not es_comando_de_alarma(command):
        return False
    cmd = normalizar(command)
    if re.match(r"^(abre|abrir|abreme|inicia|ejecuta)\b", cmd):
        return False  # "abre la app de alarmas": eso es para el módulo de apps

    if PATRON_BORRAR.search(cmd):
        _borrar(cmd, memory, save_memory_fn, speak_fn)
        return True

    # "qué alarmas tengo" (sin hora: con hora es para poner una)
    if PATRON_LISTAR.search(cmd) and not PATRON_HORA.search(cmd):
        _listar(memory, speak_fn)
        return True

    hm = _leer_hora(cmd)
    if hm is None:
        speak_fn("No entendí la hora, dime algo como: alarma a las 7 y media")
        return True
    hora, minuto = hm
    if hora > 23 or minuto > 59:
        speak_fn("Esa hora no es válida")
        return True

    fecha = _leer_fecha(cmd, hora, minuto)
    mensaje = ("Buenos días, es hora de levantarte" if _es_despertar(cmd)
               else f"Alarma de las {_hora_texto(hora, minuto)}")
    alarma = {"hora": hora, "minuto": minuto, "mensaje": mensaje}
    if fecha:
        alarma["fecha"] = fecha

    # Una sola alarma por hora/fecha: si ya había una igual, se reemplaza.
    memory["alarmas"] = [a for a in memory.get("alarmas", []) if not _misma(a, alarma)]
    memory["alarmas"].append(alarma)
    save_memory_fn(memory)
    _programar_alarma(alarma, speak_fn, memory, save_memory_fn)

    if fecha:
        speak_fn(f"Listo, alarma para {_dia_texto(fecha)} a las "
                 f"{_hora_texto(hora, minuto)}, solo una vez.")
    else:
        speak_fn(f"Listo, alarma puesta para las {_hora_texto(hora, minuto)}, todos los días.")
    return True
