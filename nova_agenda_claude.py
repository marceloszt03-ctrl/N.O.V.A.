"""
Módulo de agenda para NOVA: tareas, eventos y proyectos.

Se guarda en agenda.json (separado de memory.json, para que no se mande
completo al modelo en cada pregunta).

Comandos que entiende:
  Agregar:  "agrega tarea comprar filamento"
            "anota evento cita con el dentista el viernes"
            "guarda proyecto armadura de Odiseo"
  Listar:   "qué tareas tengo" / "dime mis eventos" / "mis proyectos"
            "qué tengo pendiente" (muestra todo)
  Borrar:   "borra la tarea 2" / "completé la tarea 1" / "quita el evento 3"
"""

import re
from datetime import datetime
from pathlib import Path

from nova_json_claude import cargar_json, guardar_json
from nova_util_claude import normalizar as _normalizar, palabras as _palabras

# Anclado a la carpeta del script (como paginas.json y recuerdos.json).
AGENDA_FILE = Path(__file__).resolve().parent / "agenda.json"
CATEGORIAS = ["tareas", "eventos", "proyectos"]
SINGULAR = {"tarea": "tareas", "evento": "eventos", "proyecto": "proyectos"}
NUMEROS = {"uno": 1, "primera": 1, "primero": 1, "primer": 1, "dos": 2, "segunda": 2,
           "segundo": 2, "tres": 3, "tercera": 3, "tercero": 3, "cuatro": 4, "cuarta": 4,
           "cuarto": 4, "cinco": 5, "quinta": 5, "quinto": 5, "seis": 6, "siete": 7,
           "ocho": 8, "nueve": 9, "diez": 10}


# -------------------------
# GUARDAR / CARGAR
# -------------------------
def _cargar():
    # Lectura segura (ver nova_json_claude.py): si agenda.json se daña, no se cierra
    data = cargar_json(AGENDA_FILE, {})
    for cat in CATEGORIAS:
        data.setdefault(cat, [])
    return data


def _guardar(agenda):
    guardar_json(AGENDA_FILE, agenda)


# -------------------------
# PATRONES
# -------------------------
PATRON_AGREGAR = re.compile(
    r"^(?:agrega|agregame|anade|anademe|anota|anotame|apunta|apuntame|guarda|pon|crea)\s+"
    r"(?:una?\s+|el\s+|la\s+|nueva?\s+|otra?\s+)*(tarea|evento|proyecto)\s+(?:de\s+|que\s+)?(.+)$")
_VERBO_BORRAR = (r"(?:borra|elimina|quita|tacha|completa|complete|termine|ya termine|acabe|"
                 r"ya acabe|ya hice|hice|marca como hecha|marca como hecho)")
_NUM = r"\d+|" + "|".join(NUMEROS)
PATRON_BORRAR_NUM = re.compile(
    rf"{_VERBO_BORRAR}\s+(?:la\s+|el\s+)?(tarea|evento|proyecto)\s+(?:numero\s+)?({_NUM})\b")
PATRON_BORRAR_TEXTO = re.compile(
    rf"^{_VERBO_BORRAR}\s+(?:la\s+|el\s+)?(tarea|evento|proyecto)\s+(?:de\s+)?(.+)$")
# Para listar hace falta una frase corta tipo pregunta/orden: así "tengo que hacer
# una tarea de matemáticas, ¿me ayudas?" ya no te lee la lista de tareas.
PATRON_LISTAR = re.compile(r"^(?:nova )?(?:que|cuales|cuantas|cuantos|dime|lista|listame|muestrame|"
                           r"ensename|lee|leeme|ver|mis|tengo)\b")


def _decir_lista(agenda, categoria, speak_fn):
    items = agenda[categoria]
    if not items:
        speak_fn(f"No hay {categoria} en tu agenda.")
        return
    partes = [f"{i}, {item['texto']}" for i, item in enumerate(items, start=1)]
    nombre = categoria[:-1] if len(items) == 1 else categoria  # "1 tarea" / "2 tareas"
    speak_fn(f"Tienes {len(items)} {nombre}. " + ". ".join(partes))


def _numero(texto):
    return NUMEROS[texto] if texto in NUMEROS else int(texto)


def _quitar(agenda, categoria, indice, speak_fn):
    quitado = agenda[categoria].pop(indice)
    _guardar(agenda)
    speak_fn(f"Listo, quité: {quitado['texto']}")


# -------------------------
# FUNCIÓN PRINCIPAL
# -------------------------
def agenda_system(command, speak_fn):
    """Regresa True si el comando era de agenda; False si debe seguir al resto de NOVA."""
    original = command.strip().rstrip(".")
    cmd = _normalizar(original)

    # 1) Agregar
    match = PATRON_AGREGAR.match(cmd)
    if match:
        singular = match.group(1)
        # Se usa el texto original (con acentos y mayúsculas) para guardarlo bonito
        texto = re.split(rf"\b{singular}\b", original, maxsplit=1, flags=re.IGNORECASE)[-1]
        texto = re.sub(r"^\s*(?:de|que)\s+", "", texto, flags=re.IGNORECASE).strip()
        if not texto:
            speak_fn(f"¿Qué {singular} quieres que anote?")
            return True
        agenda = _cargar()
        agenda[SINGULAR[singular]].append({"texto": texto, "creado": datetime.now().isoformat()})
        _guardar(agenda)
        speak_fn(f"Anotado en {SINGULAR[singular]}: {texto}")
        return True

    # 2) Borrar / completar por número: "borra la tarea 2", "completé la tarea uno"
    match = PATRON_BORRAR_NUM.search(cmd)
    if match:
        singular, numero = match.group(1), _numero(match.group(2))
        agenda = _cargar()
        categoria = SINGULAR[singular]
        if 1 <= numero <= len(agenda[categoria]):
            _quitar(agenda, categoria, numero - 1, speak_fn)
        else:
            speak_fn(f"No tengo {'una' if singular == 'tarea' else 'un'} {singular} "
                     f"con el número {numero}.")
        return True

    # 3) Borrar / completar por nombre: "ya terminé la tarea comprar filamento"
    match = PATRON_BORRAR_TEXTO.search(cmd)
    if match:
        singular, buscado = match.group(1), set(_palabras(match.group(2)))
        agenda = _cargar()
        categoria = SINGULAR[singular]
        puntajes = [(len(buscado & set(_palabras(item["texto"]))), i)
                    for i, item in enumerate(agenda[categoria])]
        puntajes = [p for p in puntajes if p[0] > 0]
        if not puntajes:
            speak_fn(f"No encontré esa {singular} en tu agenda." if singular == "tarea"
                     else f"No encontré ese {singular} en tu agenda.")
            return True
        puntajes.sort(reverse=True)
        if len(puntajes) > 1 and puntajes[0][0] == puntajes[1][0]:
            speak_fn("Hay varias parecidas. Dime el número; por ejemplo: borra la "
                     f"{singular} {puntajes[0][1] + 1}.")
            return True
        _quitar(agenda, categoria, puntajes[0][1], speak_fn)
        return True

    # 4) Listar (solo frases cortas que empiezan como pregunta u orden)
    sin_signos = " ".join(_palabras(cmd))
    if PATRON_LISTAR.match(sin_signos) and len(sin_signos.split()) <= 7:
        agenda = _cargar()
        for categoria in CATEGORIAS:
            if re.search(rf"\b{categoria}\b", sin_signos):
                _decir_lista(agenda, categoria, speak_fn)
                return True

        # Listar todo
        if re.search(r"\b(pendientes?|agenda)\b", sin_signos):
            if not any(agenda[c] for c in CATEGORIAS):
                speak_fn("No tienes nada pendiente.")
            else:
                for categoria in CATEGORIAS:
                    if agenda[categoria]:
                        _decir_lista(agenda, categoria, speak_fn)
            return True

    return False
