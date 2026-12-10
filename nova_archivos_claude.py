"""
Módulo de archivos para NOVA (solo Windows).

Al arrancar indexa los discos fijos en segundo plano (nombres de archivos y
carpetas, sin leer su contenido), así las búsquedas son instantáneas.

Comandos:
  "abre el archivo tesis final"      -> lo abre si hay una coincidencia clara
  "abre la carpeta proyecto nova"    -> abre la carpeta en el Explorador
  "busca el archivo factura"         -> lista hasta 3 coincidencias; di "uno", "dos"...
  "ejecuta el archivo instalador"    -> si es un programa/script, pide confirmación# noqa

También funciona sin decir "archivo": si "abre mi tesis" no es una app ni una página,# noqa
NOVA intenta encontrar un archivo o carpeta con ese nombre.
"""

import os
import re
import ctypes
import heapq
import sys
import time
import threading
import subprocess
import unicodedata
from pathlib import Path

from nova_util_claude import es_afirmativo, es_negativo

# Carpetas que no vale la pena revisar (sistema, programas, basura de desarrollo)# noqa
EXCLUIR_DIRS = {
    "windows", "program files", "program files (x86)", "programdata", "appdata",# noqa
    "system volume information", "recovery", "node_modules", ".git", "__pycache__",# noqa
    "site-packages", "venv", ".venv",
}

# Estos NO se abren directo: NOVA pide confirmación antes de ejecutarlos
EXT_EJECUTABLES = {
    ".exe", ".bat", ".cmd", ".com", ".msi", ".ps1", ".vbs", ".js", ".jse",
    ".wsf", ".scr", ".lnk", ".jar", ".reg", ".py", ".pyw",
}

# Verbos exactos: antes "abr\w*" agarraba "abril" y "corre" agarraba "¿qué tan rápido corre...?"
PATRON_ABRIR = re.compile(r"\b(abre|abrir|abreme|abrelo|abrela|ejecuta|ejecutar|inicia|iniciar)\b")
PATRON_BUSCAR = re.compile(r"\b(busca\w*|encuentra\w*|localiza\w*)\b")

RELLENO = {
    "el", "la", "los", "las", "mi", "mis", "un", "una", "archivo", "archivos", "carpeta",# noqa
    "carpetas", "documento", "por", "favor", "que", "se", "llama", "llamado", "llamada",# noqa
    "de", "en", "compu", "computadora", "pc", "con", "nombre",
}

NUMEROS = {"1": 1, "uno": 1, "primero": 1, "primer": 1, "2": 2, "dos": 2, "segundo": 2,# noqa
           "3": 3, "tres": 3, "tercero": 3, "tercer": 3}
# El índice se vuelve a armar en segundo plano si tiene más de 30 minutos,
# así encuentra archivos nuevos sin reiniciar NOVA (mientras, usa el anterior).
REINDEXAR_SEGUNDOS = 30 * 60

_indice = []        # lista de (nombre_normalizado, ruta, es_carpeta)
_listo = False
_hilo = None
_indexado_en = 0.0
_pendiente = None   # {"tipo": "elegir", "rutas": [...]} o {"tipo": "confirmar", "ruta": ...}# noqa


def _normalizar(texto):
    texto = texto.lower()
    if texto.isascii():
        return texto.strip()
    texto = unicodedata.normalize("NFD", texto)
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


# -------------------------
# INDEXADO (en segundo plano)
# -------------------------
def _raices():
    if os.name != "nt":
        return [str(Path.home())]
    raices = []
    mascara = ctypes.windll.kernel32.GetLogicalDrives()
    for i in range(26):
        if mascara & (1 << i):
            letra = f"{chr(65 + i)}:\\"
            if ctypes.windll.kernel32.GetDriveTypeW(letra) == 3:  # 3 = disco fijo# noqa
                raices.append(letra)
    return raices


def _indexar():
    global _indice, _listo, _indexado_en
    nuevo = []
    for raiz in _raices():
        pila = [raiz]
        while pila:
            carpeta = pila.pop()
            try:
                with os.scandir(carpeta) as entradas:
                    for e in entradas:
                        try:
                            if e.is_dir(follow_symlinks=False):
                                if e.name.lower() in EXCLUIR_DIRS or e.name.startswith("$"):# noqa
                                    continue
                                nuevo.append((_normalizar(e.name), e.path, True))# noqa
                                pila.append(e.path)
                            else:
                                nuevo.append((_normalizar(e.name), e.path, False))# noqa
                        except OSError:
                            continue
            except OSError:
                continue
    _indice = nuevo
    _listo = True
    _indexado_en = time.time()


def iniciar_indice():
    """Llama esto una vez al arrancar NOVA; el indexado corre en segundo plano."""# noqa
    global _hilo
    vencido = _listo and time.time() - _indexado_en > REINDEXAR_SEGUNDOS
    if _hilo is None or (vencido and not _hilo.is_alive()):
        _hilo = threading.Thread(target=_indexar, daemon=True)
        _hilo.start()


# -------------------------
# BÚSQUEDA Y APERTURA
# -------------------------
def _buscar(tokens, solo_carpetas):
    consulta = " ".join(tokens)
    candidatos = []
    for nombre, ruta, es_dir in _indice:
        if solo_carpetas is not None and es_dir != solo_carpetas:
            continue
        if all(t in nombre for t in tokens):
            exacto = Path(nombre).stem == consulta or nombre == consulta
            candidatos.append((not exacto, len(nombre), ruta, es_dir))
    mejores = heapq.nsmallest(3, candidatos)
    return [(ruta, es_dir, not no_exacto) for no_exacto, _, ruta, es_dir in mejores]# noqa


def _lanzar(ruta, speak_fn):
    try:
        if os.name == "nt":
            os.startfile(ruta)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", ruta])
        speak_fn(f"Abriendo {Path(ruta).name}")
    except Exception as e:
        print("Error:", e)
        speak_fn("No pude abrirlo.")


def _abrir(ruta, speak_fn):
    global _pendiente
    p = Path(ruta)
    if p.is_file() and p.suffix.lower() in EXT_EJECUTABLES:
        _pendiente = {"tipo": "confirmar", "ruta": ruta}
        speak_fn(f"{p.name} es un programa o script. ¿Seguro que lo ejecuto?")
        return
    _lanzar(ruta, speak_fn)


def archivos_system(command, speak_fn):
    """Regresa True si el comando se manejó aquí; False si debe seguir al resto de NOVA."""# noqa
    global _pendiente
    cmd = _normalizar(command)
    palabras = re.findall(r"[a-z0-9ñ]+", cmd)

    # 0) ¿Es la respuesta a algo que NOVA preguntó antes?
    if _pendiente is not None:
        pendiente, _pendiente = _pendiente, None
        if pendiente["tipo"] == "elegir":
            for p in palabras:
                n = NUMEROS.get(p)
                if n and n <= len(pendiente["rutas"]):
                    _abrir(pendiente["rutas"][n - 1], speak_fn)
                    return True
        else:
            if es_afirmativo(cmd):
                _lanzar(pendiente["ruta"], speak_fn)
                return True
            if es_negativo(cmd):
                speak_fn("Cancelado.")
                return True
        # Si dijo otra cosa, se descarta lo pendiente y se sigue normal

    es_abrir = PATRON_ABRIR.search(cmd)
    es_buscar = PATRON_BUSCAR.search(cmd)
    explicito = any(p in cmd for p in ("archivo", "carpeta", "documento")) or "en mi compu" in cmd# noqa

    if not es_abrir and not (es_buscar and explicito):
        return False  # "busca X" sin más podría ser una búsqueda en internet: no lo toca# noqa

    accion = "buscar" if es_buscar else "abrir"

    resto = PATRON_BUSCAR.sub(" ", PATRON_ABRIR.sub(" ", cmd))
    tokens = [t for t in re.findall(r"[\w\-]+", resto) if t not in RELLENO]
    if not tokens:
        if explicito:
            speak_fn("¿Cuál archivo o carpeta?")
            return True
        return False

    solo_carpetas = True if "carpeta" in cmd else (False if ("archivo" in cmd or "documento" in cmd) else None)# noqa

    iniciar_indice()
    if not _listo:
        speak_fn("Todavía estoy revisando los archivos de tu compu, intenta de nuevo en un momento.")# noqa
        return True

    resultados = _buscar(tokens, solo_carpetas)
    if not resultados:
        if explicito:
            speak_fn("No encontré nada con ese nombre.")
            return True
        return False  # quizá no era un archivo; que lo maneje el resto de NOVA

    # Abrir directo si la coincidencia es clara
    if accion == "abrir":
        claro = len(resultados) == 1 or (resultados[0][2] and not resultados[1][2])# noqa
        if claro:
            _abrir(resultados[0][0], speak_fn)
            return True

    # Si no, ofrecer opciones
    rutas = [r[0] for r in resultados]
    _pendiente = {"tipo": "elegir", "rutas": rutas}
    partes = [f"{i}, {Path(r).name}, en {Path(r).parent.name or 'la raíz'}" for i, r in enumerate(rutas, start=1)]# noqa
    speak_fn(f"Encontré {len(rutas)}. " + ". ".join(partes) + ". ¿Cuál abro?")
    return True
