"""
Herramientas que el cerebro (modelo de nube u Ollama) puede usar en NOVA FUSIÓN.

Mezcla los módulos de NOVA (memoria, alarmas, recordatorios, agenda, páginas,
apps) con herramientas inspiradas en OpenUltron (clima con Open-Meteo, búsqueda
web, noticias, multimedia, brillo, bloquear, ver la pantalla, resumen del día,
modo piloto). Licencia Apache 2.0 de OpenUltron, ver CREDITOS.md.

Cada herramienta regresa un texto (o datos) que vuelve al modelo, o
{"final": texto} para contestarle al usuario directamente.
"""

import base64
import json
import os
import re
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime

import nova_pc_claude as pc
from nova_seguridad_claude import no_confiable, registrar
from nova_util_claude import normalizar


def _f(nombre, descripcion, propiedades=None, requeridos=None):
    return {"type": "function", "function": {
        "name": nombre, "description": descripcion,
        "parameters": {"type": "object", "properties": propiedades or {},
                       "required": requeridos or []}}}


_S = {"type": "string"}
_I = {"type": "integer"}
_B = {"type": "boolean"}

TOOLS = [
    _f("clima", "Clima actual y pronóstico de hoy y mañana de una ciudad.", {"lugar": _S}),
    _f("buscar_web", "Busca en internet información actual (resultados con título y resumen).",
       {"consulta": _S}, ["consulta"]),
    _f("noticias", "Noticias recientes de un tema o del día.", {"tema": _S}),
    _f("recordar", "Guarda un dato duradero del usuario en la memoria de NOVA.", {"dato": _S}, ["dato"]),
    _f("ver_recuerdos", "Lista lo que NOVA recuerda del usuario."),
    _f("poner_recordatorio", "Programa un recordatorio. Usa en_minutos o a_las (HH:MM, 24 h).",
       {"texto": _S, "en_minutos": _I, "a_las": _S}, ["texto"]),
    _f("poner_alarma", "Pone una alarma a una hora (HH:MM, 24 h); diaria salvo una_vez=true.",
       {"hora": _S, "una_vez": _B}, ["hora"]),
    _f("agregar_a_agenda", "Agrega una tarea, evento o proyecto a la agenda.",
       {"categoria": {"type": "string", "enum": ["tarea", "evento", "proyecto"]}, "texto": _S},
       ["categoria", "texto"]),
    _f("ver_agenda", "Lee las tareas, eventos y proyectos pendientes."),
    _f("abrir_app", "Abre una aplicación instalada en la PC por su nombre.", {"nombre": _S}, ["nombre"]),
    _f("abrir_web", "Abre una página web (dirección) o busca algo en Google o YouTube.",
       {"direccion": _S, "buscar": _S, "en": {"type": "string", "enum": ["google", "youtube"]}}),
    _f("multimedia", "Controla el audio: subir_volumen, bajar_volumen, volumen (con nivel), "
       "silencio, pausa, siguiente, anterior.",
       {"accion": _S, "nivel": _I}, ["accion"]),
    _f("brillo", "Cambia el brillo de la pantalla (0-100).", {"nivel": _I}, ["nivel"]),
    _f("bloquear_pc", "Bloquea la computadora ahora."),
    _f("energia", "Apaga, reinicia o suspende la PC (siempre pide confirmación).",
       {"accion": {"type": "string", "enum": ["apagar", "reiniciar", "suspender"]}}, ["accion"]),
    _f("leer_pantalla", "Mira la pantalla del usuario y contesta una pregunta sobre ella. "
       "Solo si el usuario pregunta por su pantalla.", {"pregunta": _S}),
    _f("leer_portapapeles", "Lee el texto que el usuario copió. Solo si lo pide."),
    _f("estado_sistema", "Batería, procesador, memoria y disco de la PC."),
    _f("resumen_del_dia", "Resumen del día: fecha, clima, alarmas, recordatorios y agenda.",
       {"ciudad": _S}),
    _f("piloto", "Modo piloto: NOVA usa el mouse y el teclado para hacer una tarea en una app "
       "o página (ej. 'abre la calculadora y suma 12 más 30').", {"tarea": _S}, ["tarea"]),
]
NOMBRES = {t["function"]["name"] for t in TOOLS}


# -------------------------
# HTTP
# -------------------------
def _get_json(url, params=None, timeout=15):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "NOVA"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# -------------------------
# CLIMA (Open-Meteo: gratis y sin llave)
# -------------------------
_WMO = {
    0: "despejado", 1: "casi despejado", 2: "parcialmente nublado", 3: "nublado",
    45: "niebla", 48: "niebla", 51: "llovizna ligera", 53: "llovizna", 55: "llovizna fuerte",
    61: "lluvia ligera", 63: "lluvia", 65: "lluvia fuerte", 71: "nieve ligera", 73: "nieve",
    75: "nieve fuerte", 80: "chubascos", 81: "chubascos", 82: "chubascos fuertes",
    95: "tormenta", 96: "tormenta con granizo", 99: "tormenta con granizo",
}


def ciudad_casa():
    """La ciudad del usuario: NOVA_CIUDAD, o la que aparezca en sus recuerdos
    ("El usuario vive en Monterrey")."""
    if os.environ.get("NOVA_CIUDAD"):
        return os.environ["NOVA_CIUDAD"]
    try:
        import nova_memoria_claude as memoria
        for r in memoria._cargar():
            m = re.search(r"\bvive en ([A-ZÁÉÍÓÚÑa-záéíóúñ .]+)", r["texto"])
            if m:
                return m.group(1).strip(" .")
    except Exception:
        pass
    return ""


def clima(lugar=""):
    lugar = (lugar or ciudad_casa()).strip()[:100]
    if not lugar:
        return "No sé tu ciudad. Dime: recuerda que vivo en (tu ciudad)."
    geo = _get_json("https://geocoding-api.open-meteo.com/v1/search",
                    {"name": lugar, "count": 1, "language": "es"})
    if not geo.get("results"):
        return f"No encontré el lugar {lugar}."
    p = geo["results"][0]
    wx = _get_json("https://api.open-meteo.com/v1/forecast", {
        "latitude": p["latitude"], "longitude": p["longitude"],
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        "timezone": "auto", "forecast_days": 2})
    cur, dia = wx.get("current", {}), wx.get("daily", {})

    def d(clave, i):
        return (dia.get(clave) or [None, None])[i]

    return {
        "lugar": f"{p.get('name')}, {p.get('admin1', '')}".strip(", "),
        "ahora": {"temp_c": cur.get("temperature_2m"), "sensacion_c": cur.get("apparent_temperature"),
                  "humedad": cur.get("relative_humidity_2m"), "viento_kmh": cur.get("wind_speed_10m"),
                  "cielo": _WMO.get(cur.get("weather_code"), "desconocido")},
        "hoy": {"max_c": d("temperature_2m_max", 0), "min_c": d("temperature_2m_min", 0),
                "prob_lluvia": d("precipitation_probability_max", 0)},
        "manana": {"max_c": d("temperature_2m_max", 1), "min_c": d("temperature_2m_min", 1),
                   "cielo": _WMO.get(d("weather_code", 1), "desconocido")},
    }


def clima_en_texto(lugar=""):
    """Para el comando instantáneo "¿cómo está el clima?" (sin modelo)."""
    datos = clima(lugar)
    if isinstance(datos, str):
        return datos
    a, h = datos["ahora"], datos["hoy"]
    texto = (f"En {datos['lugar']} está {a['cielo']}, a {round(a['temp_c'])} grados"
             f" (se sienten {round(a['sensacion_c'])}).")
    if h["max_c"] is not None:
        texto += f" Hoy, máxima de {round(h['max_c'])} y mínima de {round(h['min_c'])}"
        if h["prob_lluvia"]:
            texto += f", con {h['prob_lluvia']} por ciento de probabilidad de lluvia"
        texto += "."
    return texto


# -------------------------
# BÚSQUEDA WEB Y NOTICIAS
# -------------------------
def buscar_web(consulta):
    consulta = str(consulta or "").strip()[:200]
    try:
        from ddgs import DDGS
        hits = DDGS().text(consulta, max_results=5, region="mx-es")
        return no_confiable("una búsqueda web", json.dumps(
            [{"titulo": h.get("title", ""), "resumen": (h.get("body") or "")[:300],
              "liga": h.get("href", "")} for h in hits], ensure_ascii=False))
    except ImportError:
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(consulta))
        return "No tengo la librería ddgs para leer resultados; abrí la búsqueda en el navegador."


def noticias(tema=""):
    try:
        from ddgs import DDGS
        hits = DDGS().news(tema or "México noticias hoy", max_results=5, region="mx-es")
        return no_confiable("noticias", json.dumps(
            [{"titulo": h.get("title", ""), "fuente": h.get("source", ""),
              "fecha": h.get("date", "")} for h in hits], ensure_ascii=False))
    except ImportError:
        webbrowser.open("https://news.google.com/?hl=es-419&gl=MX")
        return "No tengo la librería ddgs; abrí Google Noticias en el navegador."


# -------------------------
# VER LA PANTALLA (modelo de visión)
# -------------------------
def leer_pantalla(pregunta=""):
    """Manda una imagen de la pantalla a un modelo de visión. Primero Ollama
    (privado, nunca sale de tu PC); si no hay, el proveedor de nube."""
    import nova_cerebro_claude as cerebro
    pregunta = (pregunta or "¿Qué hay en esta pantalla?") + " Contesta breve y en español."
    try:
        imagen = pc.imagen_pantalla_jpeg()
    except Exception as e:
        return {"final": f"No pude tomar la pantalla: {e}"}
    b64 = base64.b64encode(imagen).decode()
    registrar("leer_pantalla", pregunta)
    if cerebro.ollama_disponible():
        try:
            datos = cerebro._post_json(f"{cerebro._ollama_url()}/api/chat", {
                "model": os.environ.get("NOVA_VISION_MODELO", "qwen2.5vl:3b"), "stream": False,
                "messages": [{"role": "user", "content": pregunta, "images": [b64]}]}, timeout=180)
            return {"final": datos.get("message", {}).get("content", "").strip()
                    or "No distinguí bien la pantalla."}
        except Exception as e:
            print("[visión] Ollama falló:", e)
    if cerebro._proveedor():
        try:
            msg = cerebro.chat_openai("nube", [{"role": "user", "content": [
                {"type": "text", "text": pregunta},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}],
                modelo=os.environ.get("NOVA_VISION_NUBE") or None)
            return {"final": (msg.get("content") or "").strip() or "No distinguí bien la pantalla."}
        except Exception as e:
            print("[visión] la nube falló:", e)
    return {"final": "Para ver tu pantalla necesito un modelo de visión: instala Ollama y corre "
                     "'ollama pull qwen2.5vl:3b', o configura una llave de nube."}


# -------------------------
# PUENTES A LOS MÓDULOS DE NOVA
# -------------------------
def _con_modulo(funcion, *args):
    """Corre un módulo de NOVA que 'habla' y regresa lo que dijo."""
    dicho = []
    funcion(*args, dicho.append) if args else funcion(dicho.append)
    return " ".join(dicho) or "Hecho."


def _hora_en_palabras(hhmm):
    m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?\s*$", str(hhmm or ""))
    if not m:
        return None
    return f"{int(m.group(1))}:{int(m.group(2) or 0):02d}"


def resumen_del_dia(ciudad=""):
    import nova_nucleo_claude as nucleo
    partes = [nucleo.fecha_texto(), nucleo.hora_texto()]
    try:
        partes.append(clima_en_texto(ciudad))
    except Exception:
        pass
    mem = nucleo.memory
    hoy = datetime.now().date().isoformat()
    alarmas = [a for a in mem.get("alarmas", []) if not a.get("fecha") or a["fecha"] == hoy]
    if alarmas:
        partes.append("Alarmas de hoy: " + ", ".join(
            f"{a['hora']}:{a['minuto']:02d}" for a in sorted(alarmas, key=lambda a: (a["hora"], a["minuto"]))) + ".")
    pendientes = [s for s in mem.get("seguimientos", []) if s.get("cuando", "").startswith(hoy)]
    if pendientes:
        n = len(pendientes)
        partes.append(f"Tienes {n} {'recordatorio' if n == 1 else 'recordatorios'} para hoy.")
    try:
        import nova_agenda_claude as agenda
        a = agenda._cargar()
        n = len(a["tareas"])
        if n:
            partes.append(f"Y {n} {'tarea pendiente' if n == 1 else 'tareas pendientes'}: "
                          + ", ".join(t["texto"] for t in a["tareas"][:3]) + ".")
    except Exception:
        pass
    return " ".join(partes)


def ejecutar(nombre, args, dicho_por_usuario=""):
    """Corre la herramienta `nombre`. Nunca truena: los errores vuelven como texto."""
    if nombre not in NOMBRES:
        return f"No existe la herramienta {nombre}."
    try:
        return _ejecutar(nombre, args or {}, normalizar(dicho_por_usuario))
    except Exception as e:
        registrar("error_herramienta", nombre, e)
        return f"La herramienta {nombre} falló: {e}"


def _ejecutar(nombre, a, said):
    import nova_nucleo_claude as nucleo
    if nombre == "clima":
        return clima(a.get("lugar", ""))
    if nombre == "buscar_web":
        return buscar_web(a.get("consulta", ""))
    if nombre == "noticias":
        return noticias(a.get("tema", ""))
    if nombre == "recordar":
        import nova_memoria_claude as memoria
        return _con_modulo(memoria.memoria_system, f"recuerda que {a.get('dato', '')}")
    if nombre == "ver_recuerdos":
        import nova_memoria_claude as memoria
        return [r["texto"] for r in memoria._cargar()] or "No hay recuerdos guardados."
    if nombre == "poner_recordatorio":
        import nova_seguimiento_claude as seg
        texto = a.get("texto", "")
        if a.get("en_minutos"):
            cmd = f"recuérdame en {int(a['en_minutos'])} minutos que {texto}"
        elif _hora_en_palabras(a.get("a_las")):
            cmd = f"recuérdame a las {_hora_en_palabras(a['a_las'])} que {texto}"
        else:
            return "Necesito en_minutos o a_las."
        return _con_modulo(lambda s: seg.seguimiento_system(cmd, nucleo.memory, nucleo.save_memory, s))
    if nombre == "poner_alarma":
        import nova_alarmas_claude as alarmas
        hora = _hora_en_palabras(a.get("hora"))
        if not hora:
            return "La hora debe ser HH:MM."
        cmd = f"alarma {'para hoy ' if a.get('una_vez') else ''}a las {hora}"
        return _con_modulo(lambda s: alarmas.alarm_system(cmd, nucleo.memory, nucleo.save_memory, s))
    if nombre == "agregar_a_agenda":
        import nova_agenda_claude as agenda
        return _con_modulo(agenda.agenda_system, f"agrega {a.get('categoria', 'tarea')} {a.get('texto', '')}")
    if nombre == "ver_agenda":
        import nova_agenda_claude as agenda
        return agenda._cargar()
    if nombre == "abrir_app":
        import nova_apps_claude as apps
        dicho = []
        if apps.apps_system(f"abre {a.get('nombre', '')}", dicho.append):
            return " ".join(dicho)
        return f"No encontré la app {a.get('nombre', '')} instalada."
    if nombre == "abrir_web":
        import nova_paginas_claude as paginas
        if a.get("buscar"):
            sitio = a.get("en") or "google"
            url = paginas.BUSCADORES[sitio] + urllib.parse.quote_plus(a["buscar"])
        else:
            url = str(a.get("direccion", "")).strip()
            if not url:
                return "Falta la dirección."
            if not url.startswith("http"):
                url = "https://" + url
            # Una página que el usuario no nombró podría ser una trampa para
            # sacar datos: solo se abre si el usuario la mencionó.
            dominio = urllib.parse.urlparse(url).netloc.replace("www.", "").split(".")[0]
            if dominio and dominio not in said.replace(" ", ""):
                return ("No abro páginas que el usuario no mencionó. Pídele que te diga "
                        "la página que quiere.")
        paginas._abrir_url(url)
        registrar("abrir_web", url)
        return f"Abrí {url}."
    if nombre == "multimedia":
        return pc.multimedia(str(a.get("accion", "")).lower().replace(" ", "_"), a.get("nivel"))
    if nombre == "brillo":
        return pc.brillo(a.get("nivel", 50))
    if nombre == "bloquear_pc":
        return pc.bloquear()
    if nombre == "energia":
        return {"final": pc.energia(a.get("accion", ""))}
    if nombre == "leer_pantalla":
        if not re.search(r"\b(pantalla|monitor|ventana|estoy viendo|viendo|esto)\b", said):
            return "Solo miro la pantalla cuando el usuario pregunta por ella."
        return leer_pantalla(a.get("pregunta", ""))
    if nombre == "leer_portapapeles":
        if not re.search(r"\b(copie|copiado|portapapeles|pegue|copia)\b", said):
            return "Solo leo el portapapeles cuando el usuario lo pide."
        return no_confiable("el portapapeles", pc.portapapeles()[:4000] or "(vacío)")
    if nombre == "estado_sistema":
        return pc.estado_sistema()
    if nombre == "resumen_del_dia":
        return {"final": resumen_del_dia(a.get("ciudad", ""))}
    if nombre == "piloto":
        import nova_piloto_claude as piloto
        return {"final": piloto.ejecutar_tarea(a.get("tarea", ""))}
    return f"Herramienta {nombre} sin implementar."
