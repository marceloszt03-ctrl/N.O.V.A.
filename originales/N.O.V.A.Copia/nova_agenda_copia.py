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
import unicodedata
from datetime import datetime
from pathlib import Path

from nova_json import cargar_json, guardar_json

# Anclado a la carpeta del script (como paginas.json y recuerdos.json): antes era una ruta# noqa
# relativa, y si NOVA se abría desde otra carpeta la agenda se guardaba en otro lado.# noqa
AGENDA_FILE = Path(__file__).resolve().parent / "agenda.json"
CATEGORIAS = ["tareas", "eventos", "proyectos"]
SINGULAR = {"tarea": "tareas", "evento": "eventos", "proyecto": "proyectos"}


# -------------------------
# GUARDAR / CARGAR
# -------------------------
def _cargar():
    # Lectura segura (ver nova_json.py): si agenda.json se daña, no se cierra
    data = cargar_json(AGENDA_FILE, {})
    for cat in CATEGORIAS:
        data.setdefault(cat, [])
    return data


def _guardar(agenda):
    guardar_json(AGENDA_FILE, agenda)


def _normalizar(texto):
    """Minúsculas y sin acentos, para que 'qué' y 'que' cuenten igual."""
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


# -------------------------
# PATRONES
# -------------------------
PATRON_AGREGAR = re.compile(
    r"^(?:agrega|agregame|anade|anota|apunta|guarda)\s+(?:una?\s+|el\s+|la\s+)?(tarea|evento|proyecto)\s+(.+)$"# noqa
)
PATRON_BORRAR = re.compile(
    r"(?:borra|elimina|quita|completa|complete|termine|ya hice)\s+(?:la\s+|el\s+)?(tarea|evento|proyecto)\s+(?:numero\s+)?(\d+)"# noqa
)
PALABRAS_LISTAR = ["que", "cuales", "dime", "lista", "muestrame", "mis", "tengo"]# noqa


def _decir_lista(agenda, categoria, speak_fn):
    items = agenda[categoria]
    if not items:
        speak_fn(f"No hay {categoria} en tu agenda.")
        return
    partes = [f"{i}, {item['texto']}" for i, item in enumerate(items, start=1)]
    # "1 tarea" / "2 tareas" (antes decía "Tienes 1 tareas")
    nombre = categoria[:-1] if len(items) == 1 else categoria
    speak_fn(f"Tienes {len(items)} {nombre}. " + ". ".join(partes))


# -------------------------
# FUNCIÓN PRINCIPAL
# -------------------------
def agenda_system(command, speak_fn):
    """Regresa True si el comando era de agenda; False si debe seguir al resto de NOVA."""# noqa
    original = command.strip()
    cmd = _normalizar(original)

    # 1) Agregar
    match = PATRON_AGREGAR.match(cmd)
    if match:
        singular, _ = match.group(1), match.group(2)
        # Se usa el texto original (con acentos y mayúsculas) para guardarlo bonito# noqa
        texto = re.split(rf"\b{singular}\b", original, maxsplit=1, flags=re.IGNORECASE)[-1].strip()# noqa
        if not texto:
            speak_fn(f"¿Qué {singular} quieres que anote?")
            return True
        agenda = _cargar()
        agenda[SINGULAR[singular]].append({"texto": texto, "creado": datetime.now().isoformat()})# noqa
        _guardar(agenda)
        speak_fn(f"Anotado en {SINGULAR[singular]}: {texto}")
        return True

    # 2) Borrar / completar
    match = PATRON_BORRAR.search(cmd)
    if match:
        singular, numero = match.group(1), int(match.group(2))
        agenda = _cargar()
        categoria = SINGULAR[singular]
        if 1 <= numero <= len(agenda[categoria]):
            quitado = agenda[categoria].pop(numero - 1)
            _guardar(agenda)
            speak_fn(f"Listo, quité: {quitado['texto']}")
        else:
            speak_fn(f"No tengo un {singular} con el número {numero}.")
        return True

    # 3) Listar una categoría
    if any(p in cmd.split() for p in PALABRAS_LISTAR):
        agenda = _cargar()
        for categoria in CATEGORIAS:
            if categoria in cmd:
                _decir_lista(agenda, categoria, speak_fn)
                return True

        # 4) Listar todo
        if "pendiente" in cmd or "agenda" in cmd:
            if not any(agenda[c] for c in CATEGORIAS):
                speak_fn("No tienes nada pendiente.")
            else:
                for categoria in CATEGORIAS:
                    if agenda[categoria]:
                        _decir_lista(agenda, categoria, speak_fn)
            return True

    return False
