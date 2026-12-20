"""
Comandos instantáneos de NOVA FUSIÓN: se resuelven con una expresión regular,
sin pasar por ningún modelo (respuesta en milisegundos).

Idea tomada de OpenUltron (tabla _INSTANT de comandos sin IA, Apache 2.0, ver
CREDITOS.md), reescrita para frases en español de México.

comando_instantaneo(texto) regresa la frase que NOVA debe decir, o None si el
texto no es un comando instantáneo.
"""

import re

import nova_pc_claude as pc
from nova_util_claude import normalizar

_NUMEROS = {"cero": 0, "diez": 10, "veinte": 20, "treinta": 30, "cuarenta": 40,
            "cincuenta": 50, "sesenta": 60, "setenta": 70, "ochenta": 80,
            "noventa": 90, "cien": 100, "mitad": 50, "la mitad": 50}
_N = r"(\d{1,3}|" + "|".join(sorted(_NUMEROS, key=len, reverse=True)) + r")"


def _num(texto):
    return int(texto) if texto.isdigit() else _NUMEROS[texto]


def _clima(m):
    import nova_herramientas_claude as h
    try:
        return h.clima_en_texto((m.group("lugar") or "").strip())
    except Exception as e:
        return f"No pude consultar el clima: {e}"


def _resumen(_m):
    import nova_herramientas_claude as h
    return h.resumen_del_dia()


def _pantalla(_m):
    import nova_herramientas_claude as h
    return h.leer_pantalla("¿Qué hay en esta pantalla?")["final"]


def _cerebro(_m):
    import nova_cerebro_claude as cerebro
    return cerebro.resumen_trazas()


def _acciones(_m):
    from nova_seguridad_claude import ultimas_acciones
    acciones = ultimas_acciones(5)
    if not acciones:
        return "No he hecho ninguna acción en la PC todavía."
    return "Lo último que hice: " + "; ".join(
        f"{a.get('accion')} {a.get('detalle', '')}".strip() for a in acciones) + "."


def _captura():
    archivo = pc.captura()
    if not archivo:
        return "No pude tomar la captura."
    return f"Listo, guardé la captura en tu carpeta {archivo.parent.name} de Imágenes."


def _piloto(m):
    import nova_piloto_claude as piloto
    return piloto.ejecutar_tarea(m.group("tarea"))


_VOL = r"(?:el\s+)?(?:volumen|sonido|audio)"

# (patrón sobre el texto normalizado, función que recibe el match y regresa la frase)
COMANDOS = [
    # --- volumen y música ---
    (rf"^(?:pon|ponle|baja|sube|deja|ajusta|cambia)\s+{_VOL}\s+(?:a|al|en)\s+{_N}(?:\s*%|\s+por\s*ciento)?$",
     lambda m: pc.multimedia("volumen", _num(m.group(1)))),
    (rf"^(?:sube|subele|subir)(?:\s+(?:le|el|un poco|mas))*(?:\s+{_VOL})?(?:\s+(?:un poco|mas))?$",
     lambda m: pc.multimedia("subir_volumen")),
    (rf"^(?:baja|bajale|bajar)(?:\s+(?:le|el|un poco|mas))*(?:\s+{_VOL})?(?:\s+(?:un poco|mas))?$",
     lambda m: pc.multimedia("bajar_volumen")),
    (r"^(?:silencio|silencia\w*|mutea\w*|quita el (?:sonido|audio)|pon(?:lo)? en silencio)$",
     lambda m: pc.multimedia("silencio")),
    (r"^(?:pausa|pausala|pausalo|pon pausa|para la musica|deten la musica|"
     r"reanuda\w*|continua la musica|play|dale play|quita la pausa)$",
     lambda m: pc.multimedia("pausa")),
    (r"^(?:siguiente|la siguiente|siguiente (?:cancion|rola|tema)|"
     r"pasala|pasa(?:le)? (?:la|a la siguiente)(?: cancion| rola)?|salta(?:la)?|cambia(?:la)? de (?:cancion|rola))$",
     lambda m: pc.multimedia("siguiente")),
    (r"^(?:anterior|la anterior|(?:cancion|rola) anterior|regresa(?:la)?(?: la cancion)?|"
     r"pon la anterior|la de antes)$",
     lambda m: pc.multimedia("anterior")),

    # --- pantalla y PC ---
    (rf"^(?:pon|sube|baja|deja|ajusta|cambia)\s+(?:el\s+)?brillo\s+(?:a|al|en)\s+{_N}(?:\s*%|\s+por\s*ciento)?$",
     lambda m: pc.brillo(_num(m.group(1)))),
    (r"^(?:bloquea|bloquear|bloqueame)\s+(?:la\s+)?(?:pc|compu|computadora|pantalla|sesion|maquina)$",
     lambda m: pc.bloquear()),
    (r"^(?:toma|tomale|saca|haz)\s+(?:una\s+)?(?:captura|screenshot|foto)(?:\s+de(?:\s+la)?\s+pantalla)?$",
     lambda m: _captura()),
    (r"^(?:que|que es lo que)\s+(?:hay|ves|aparece|se ve|tengo)\s+(?:en\s+)?(?:mi|la|esta)\s+pantalla$|"
     r"^(?:lee|leeme|mira|ve|describe(?:me)?)\s+(?:mi|la)\s+pantalla$",
     _pantalla),
    (r"^(?:apaga|apagar|apagame)\s+(?:la\s+)?(?:pc|compu|computadora|maquina)$",
     lambda m: pc.energia("apagar")),
    (r"^(?:reinicia|reiniciar|reiniciame)\s+(?:la\s+)?(?:pc|compu|computadora|maquina)$",
     lambda m: pc.energia("reiniciar")),
    (r"^(?:suspende|suspender|duerme|pon a dormir)\s+(?:la\s+)?(?:pc|compu|computadora|maquina)$",
     lambda m: pc.energia("suspender")),
    (r"^(?:como esta|estado de|como va)\s+(?:la|mi)\s+(?:pc|compu|computadora|bateria|maquina)$|"
     r"^(?:cuanta|cuanto)\s+(?:bateria|pila)(?:\s+(?:me queda|tengo|queda))?$",
     lambda m: pc.estado_sistema()),

    # --- información ---
    (r"^(?:como esta|que tal esta|como va a estar|que)\s+(?:el\s+)?(?:clima|tiempo)(?:\s+(?:hoy|ahorita))?"
     r"(?:\s+(?:en|de)\s+(?P<lugar>[a-z ]{2,40}))?$|"
     r"^(?:va a llover|hace frio|hace calor)(?:\s+hoy)?(?:\s+en\s+(?P<lugar2>[a-z ]{2,40}))?$",
     lambda m: _clima(_Lugar(m))),
    (r"^(?:buenos dias|resumen del dia|mi resumen|como viene mi dia|que tengo hoy|"
     r"dame (?:el|mi) resumen(?: del dia)?)$",
     _resumen),
    (r"^(?:estadisticas|como va|como esta) (?:del|tu|el) cerebro$|^(?:que cerebro usas|que motor usas)$",
     _cerebro),
    (r"^(?:que (?:has hecho|hiciste)|ultimas acciones|historial de acciones)(?: en (?:la|mi) (?:pc|compu))?$",
     _acciones),

    # --- modo piloto: "piloto, abre la calculadora y suma 2 mas 2" ---
    (r"^(?:modo piloto|piloto|toma el control(?: y)?|usa (?:la|mi) (?:pc|compu)(?: y| para)?)[,:]?\s+(?P<tarea>.{4,})$",
     _piloto),
]
COMANDOS = [(re.compile(p), f) for p, f in COMANDOS]


class _Lugar:
    """Une los dos grupos de lugar del patrón del clima en uno."""

    def __init__(self, m):
        self._m = m

    def group(self, _nombre):
        return self._m.group("lugar") or self._m.group("lugar2") or ""


def comando_instantaneo(texto):
    t = normalizar(texto).strip(" .,!?¡¿")
    t = re.sub(r"\s+", " ", t)
    for patron, funcion in COMANDOS:
        m = patron.match(t)
        if m:
            try:
                return funcion(m)
            except Exception as e:
                return f"No pude hacerlo: {e}"
    return None
