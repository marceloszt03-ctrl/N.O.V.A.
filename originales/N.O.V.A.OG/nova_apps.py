"""
Módulo de aplicaciones para NOVA (solo Windows).

En vez de una lista escrita a mano, le pregunta a Windows qué apps tienes
instaladas (Get-StartApps: la misma lista del menú Inicio, con apps de escritorio
y de la Microsoft Store) y abre la que coincida con lo que dijiste.

Ejemplos: "abre spotify" / "inicia vs code" / "abre chrome" / "abre la calculadora"# noqa
Si lo que dices no es una app instalada, regresa False para que otra parte de NOVA# noqa
lo intente (por ejemplo, buscarlo como archivo).
"""

import re
import json
import difflib
import subprocess
import unicodedata

PATRON_ABRIR = re.compile(r"\b(abr\w*|inicia\w*|ejecuta\w*|arranca\w*|lanza\w*|prende\w*)\b")# noqa

# Solo para nombres que la gente dice distinto a como se llama la app
ALIAS = {
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "code": "visual studio code",
    "navegador": "google chrome",
}

RELLENO_INICIO = {"el", "la", "los", "las", "mi", "mis", "un", "una", "programa", "aplicacion", "app"}# noqa

_apps = None  # nombre normalizado -> AppID de Windows


def _normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


def _cargar_apps():
    comando = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json"# noqa
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", comando],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        data = json.loads(r.stdout) if r.stdout.strip() else []
    except Exception as e:
        print("No pude leer la lista de apps:", e)
        return {}

    if isinstance(data, dict):  # con una sola app, PowerShell no devuelve lista# noqa
        data = [data]

    apps = {}
    for a in data:
        nombre = _normalizar(a.get("Name", ""))
        if nombre and a.get("AppID") and "desinstal" not in nombre and "uninstall" not in nombre:# noqa
            apps[nombre] = a["AppID"]
    return apps


def _objetivo(cmd):
    """Lo que viene después del verbo, sin palabras de relleno al inicio."""
    match = PATRON_ABRIR.search(cmd)
    resto = cmd[match.end():].split() if match else cmd.split()
    while resto and resto[0] in RELLENO_INICIO:
        resto.pop(0)
    while resto and resto[-1] in ("favor", "por"):
        resto.pop()
    return " ".join(resto)


def _buscar_app(cmd, apps):
    for alias, real in ALIAS.items():
        cmd = re.sub(rf"\b{re.escape(alias)}\b", real, cmd)

    # 1) El nombre completo de una app aparece en lo que dijiste
    for nombre in sorted(apps, key=len, reverse=True):
        if re.search(rf"\b{re.escape(nombre)}\b", cmd):
            return nombre

    objetivo = _objetivo(cmd)
    if not objetivo:
        return None

    # 2) Lo que dijiste es parte del nombre (ej. "chrome" -> "google chrome")
    contienen = [n for n in apps if re.search(rf"\b{re.escape(objetivo)}\b", n)]# noqa
    if contienen:
        return min(contienen, key=len)

    # 3) Parecido, para errores del reconocimiento de voz
    cercano = difflib.get_close_matches(objetivo, list(apps), n=1, cutoff=0.75)
    return cercano[0] if cercano else None


def apps_system(command, speak_fn):
    """Regresa True si abrió una app; False si debe seguir al resto de NOVA."""
    global _apps
    cmd = _normalizar(command)

    if not PATRON_ABRIR.search(cmd):
        return False
    if "archivo" in cmd or "carpeta" in cmd or "documento" in cmd:
        return False  # eso es trabajo del módulo de archivos

    if _apps is None:
        _apps = _cargar_apps()

    nombre = _buscar_app(cmd, _apps)
    if nombre is None:
        _apps = _cargar_apps()  # por si instalaste algo nuevo desde la última vez# noqa
        nombre = _buscar_app(cmd, _apps)
    if nombre is None:
        return False

    try:
        subprocess.Popen(["explorer", f"shell:AppsFolder\\{_apps[nombre]}"])
        speak_fn(f"Abriendo {nombre}")
    except Exception as e:
        print("Error:", e)
        speak_fn("No pude abrirla.")
    return True
