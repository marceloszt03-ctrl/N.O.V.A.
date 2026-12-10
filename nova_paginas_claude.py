"""
Módulo de páginas web para NOVA.

Las páginas se guardan en paginas.json (nombre -> dirección). NOVA abre una
página cuando oye un verbo de abrir y el nombre de una página que conoce;
tolera errores de dictado (ej. "yutub" abre youtube).

Comandos:
  Abrir:    "abre youtube" / "quiero ver youtube" / "llévame a mi correo"
  Enseñar:  "agrega la página github es github punto com"
  Olvidar:  "olvida la página github"
  Listar:   "qué páginas conoces"
"""

import os
import re
import difflib
import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import quote_plus

from nova_json_claude import cargar_json, guardar_json
from nova_util_claude import normalizar as _normalizar

# Anclado a la carpeta del script, para que funcione sin importar desde dónde se ejecute# noqa
PAGINAS_FILE = Path(__file__).resolve().parent / "paginas.json"

PAGINAS_BASE = {
    "youtube": "https://youtube.com",
    "google": "https://google.com",
}

# Verbos exactos: antes "abr\w*" también agarraba "abril" y "entra\w*" agarraba "entrada".
PATRON_ABRIR = re.compile(r"\b(abre|abrir|abreme|abrelo|abrela|abran|entra|entrar|entrame|metete|"
                          r"ve a|vete a|quiero ver|ponme|llevame|muestrame)\b")

# Búsquedas: "busca gatos graciosos en youtube", "pon lo-fi en youtube",
# "busca en google recetas de pozole", "googlea el clima en Monterrey"
BUSCADORES = {
    "youtube": "https://www.youtube.com/results?search_query=",
    "google": "https://www.google.com/search?q=",
}
PATRON_BUSCAR_EN = re.compile(
    r"^(?:busca|buscame|buscar|pon|ponme|reproduce|quiero ver|quiero escuchar)\s+(.+?)\s+en\s+(youtube|google)$")
PATRON_BUSCAR_EN_2 = re.compile(
    r"^(?:busca|buscame|buscar)\s+en\s+(youtube|google)\s+(.+)$")
PATRON_GOOGLEA = re.compile(r"^(?:googlea|googlear|busca en internet|buscame en internet)\s+(.+)$")
PATRON_AGREGAR = re.compile(
    r"^(?:agrega|anade|guarda|aprende)\s+(?:la\s+)?pagina\s+(.+?)\s+(?:es|con direccion|direccion)\s+(.+)$"# noqa
)
PATRON_OLVIDAR = re.compile(r"^(?:olvida|borra|elimina|quita)\s+(?:la\s+)?pagina\s+(.+)$")# noqa


CHROME_RUTAS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]


def _abrir_url(url):
    """Abre la página en Chrome si está instalado; si no, en el navegador predeterminado."""# noqa
    for ruta in CHROME_RUTAS:
        if os.path.exists(ruta):
            subprocess.Popen([ruta, url])
            return
    webbrowser.open(url)


def _cargar():
    if not PAGINAS_FILE.exists():
        _guardar(PAGINAS_BASE)
        return dict(PAGINAS_BASE)
    # Lectura y escritura seguras (ver nova_json_claude.py): si paginas.json se daña,# noqa
    # se aparta y NOVA vuelve a las páginas base en vez de cerrarse.
    return cargar_json(PAGINAS_FILE, PAGINAS_BASE)


def _guardar(paginas):
    guardar_json(PAGINAS_FILE, paginas)


def _limpiar_direccion(texto):
    """Convierte lo dictado ('github punto com') en una dirección usable."""
    texto = texto.replace(" punto ", ".").replace(" ", "")
    if "." not in texto:
        return None
    if not texto.startswith("http"):
        texto = "https://" + texto
    return texto


def _buscar_pagina(cmd, paginas):
    # 1) El nombre aparece tal cual (los nombres largos primero, ej. "mi correo" antes que "correo")# noqa
    for nombre in sorted(paginas, key=len, reverse=True):
        if re.search(rf"\b{re.escape(nombre)}\b", cmd):
            return nombre
    # 2) Parecido: tolera errores del reconocimiento de voz
    for palabra in cmd.split():
        cercano = difflib.get_close_matches(palabra, list(paginas), n=1, cutoff=0.8)# noqa
        if cercano:
            return cercano[0]
    return None


def paginas_system(command, speak_fn):
    """Regresa True si el comando se manejó aquí; False si debe seguir al resto de NOVA."""# noqa
    cmd = _normalizar(command).rstrip(".!?¿¡ ").lstrip("¿¡ ")

    # 0) Buscar algo en YouTube o Google
    consulta = None
    match = PATRON_BUSCAR_EN.match(cmd)
    if match:
        consulta, sitio = match.group(1), match.group(2)
    else:
        match = PATRON_BUSCAR_EN_2.match(cmd)
        if match:
            sitio, consulta = match.group(1), match.group(2)
        else:
            match = PATRON_GOOGLEA.match(cmd)
            if match:
                consulta, sitio = match.group(1), "google"
    if consulta:
        _abrir_url(BUSCADORES[sitio] + quote_plus(consulta))
        speak_fn(f"Buscando {consulta} en {'YouTube' if sitio == 'youtube' else 'Google'}.")
        return True

    # 1) Enseñar una página nueva
    match = PATRON_AGREGAR.match(cmd)
    if match:
        nombre = match.group(1).strip()
        direccion = _limpiar_direccion(match.group(2))
        if direccion is None:
            speak_fn("No entendí la dirección. Dímela como: github punto com")
            return True
        paginas = _cargar()
        paginas[nombre] = direccion
        _guardar(paginas)
        speak_fn(f"Listo, ya conozco {nombre}.")
        return True

    # 2) Olvidar una página
    match = PATRON_OLVIDAR.match(cmd)
    if match:
        nombre = match.group(1).strip()
        paginas = _cargar()
        if nombre in paginas:
            del paginas[nombre]
            _guardar(paginas)
            speak_fn(f"Olvidé la página {nombre}.")
        else:
            speak_fn(f"No conozco una página llamada {nombre}.")
        return True

    # 3) Listar
    if re.search(r"\bpaginas?\b", cmd) and any(
            p in cmd.split() for p in ["que", "cuales", "dime", "conoces", "sabes"]):
        paginas = _cargar()
        speak_fn("Conozco: " + ", ".join(paginas))
        return True

    # 4) Abrir (necesita un verbo de abrir Y el nombre de una página conocida)
    if PATRON_ABRIR.search(cmd):
        paginas = _cargar()
        nombre = _buscar_pagina(cmd, paginas)
        if nombre:
            _abrir_url(paginas[nombre])
            speak_fn(f"Abriendo {nombre}")
            return True

    # Si no es una página conocida, se devuelve False para que lo maneje otra parte# noqa
    # (por ejemplo tu open_program para programas como Discord o Steam)
    return False
