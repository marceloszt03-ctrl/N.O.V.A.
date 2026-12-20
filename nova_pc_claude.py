"""
Control del PC para NOVA FUSIÓN (basado en OpenUltron: assistant_tools.py y
pc_control.py; licencia Apache 2.0, ver CREDITOS.md).

Todo es instantáneo (sin modelo): volumen, música, brillo, bloquear, capturas,
estado del sistema, portapapeles y apagar/reiniciar/suspender (estas tres
piden confirmación). Funciona en Windows; en otros sistemas responde que no
está disponible en vez de tronar.
"""

import ctypes
import datetime
import os
import subprocess
import sys
from pathlib import Path

from nova_seguridad_claude import confirmaciones, registrar

ES_WINDOWS = os.name == "nt"
NO_WINDOWS = "Eso solo lo puedo hacer en Windows."

# Teclas virtuales de multimedia (las mismas que usa OpenUltron)
_VK = {
    "pausa": 0xB3, "siguiente": 0xB0, "anterior": 0xB1, "detener": 0xB2,
    "silencio": 0xAD, "bajar_volumen": 0xAE, "subir_volumen": 0xAF,
}


def _tecla(vk, veces=1):
    for _ in range(veces):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def _powershell(comando, timeout=20):
    return subprocess.run(
        ["powershell", "-NoProfile", "-Command", comando],
        capture_output=True, text=True, timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# -------------------------
# MULTIMEDIA
# -------------------------
def multimedia(accion, nivel=None):
    """accion: subir_volumen, bajar_volumen, volumen (con nivel 0-100),
    silencio, pausa, siguiente, anterior, detener."""
    if not ES_WINDOWS:
        return NO_WINDOWS
    if accion == "volumen" and nivel is not None:
        nivel = max(0, min(int(nivel), 100))
        _tecla(_VK["bajar_volumen"], 50)          # hasta 0...
        _tecla(_VK["subir_volumen"], round(nivel / 2))  # ...y sube de 2 en 2
        return f"Volumen al {nivel} por ciento."
    if accion in ("subir_volumen", "bajar_volumen"):
        _tecla(_VK[accion], 5)
        return "Subí el volumen." if accion == "subir_volumen" else "Bajé el volumen."
    if accion in _VK:
        _tecla(_VK[accion])
        return {"pausa": "Listo.", "siguiente": "Siguiente.", "anterior": "Anterior.",
                "silencio": "Listo.", "detener": "Detenido."}[accion]
    return f"No conozco la acción {accion}."


def brillo(nivel):
    if not ES_WINDOWS:
        return NO_WINDOWS
    nivel = max(0, min(int(nivel), 100))
    r = _powershell(
        "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
        f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1;Brightness={nivel}}}) | Out-Null")
    return (f"Brillo al {nivel} por ciento." if r.returncode == 0
            else "Esta pantalla no deja cambiar el brillo (los monitores externos casi nunca dejan).")


def bloquear():
    if not ES_WINDOWS:
        return NO_WINDOWS
    registrar("bloquear_pc")
    ctypes.windll.user32.LockWorkStation()
    return "Bloqueando la computadora."


def energia(accion):
    """apagar, reiniciar o suspender: siempre con confirmación."""
    if not ES_WINDOWS:
        return NO_WINDOWS
    comandos = {
        "apagar": ["shutdown", "/s", "/t", "5"],
        "reiniciar": ["shutdown", "/r", "/t", "5"],
        "suspender": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    }
    if accion not in comandos:
        return "Puedo apagar, reiniciar o suspender la computadora."

    def hacerlo():
        registrar("energia", accion)
        subprocess.Popen(comandos[accion])
        return f"Va. {accion.capitalize()} en unos segundos."

    verbo = {"apagar": "apagar", "reiniciar": "reiniciar", "suspender": "suspender"}[accion]
    return confirmaciones.preparar(
        f"¿Seguro que quieres {verbo} la computadora? Lo que no hayas guardado se puede perder. "
        "Di sí o cancela.", hacerlo)


# -------------------------
# PANTALLA
# -------------------------
def captura(carpeta=None):
    """Guarda una captura de toda la pantalla y regresa la ruta (o None)."""
    carpeta = Path(carpeta or Path.home() / "Pictures" / "NOVA")
    carpeta.mkdir(parents=True, exist_ok=True)
    archivo = carpeta / datetime.datetime.now().strftime("captura_%Y-%m-%d_%H-%M-%S.png")
    try:
        from PIL import ImageGrab
        ImageGrab.grab().save(archivo)
    except Exception:
        try:
            import mss
            with mss.mss() as sct:
                sct.shot(mon=-1, output=str(archivo))
        except Exception:
            return None
    registrar("captura", archivo)
    return archivo


def imagen_pantalla_jpeg(lado=896):
    """La pantalla como JPEG (bytes), reducida, para un modelo de visión."""
    import io
    from PIL import ImageGrab
    img = ImageGrab.grab()
    img.thumbnail((lado, lado))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=70)
    return buf.getvalue()


# -------------------------
# SISTEMA
# -------------------------
def estado_sistema():
    """Batería, procesador, memoria y disco (con psutil si está instalado)."""
    try:
        import psutil
    except ImportError:
        return "Para ver el estado del sistema instala psutil: pip install psutil"
    partes = [f"procesador al {psutil.cpu_percent(interval=0.5):.0f} por ciento",
              f"memoria al {psutil.virtual_memory().percent:.0f} por ciento"]
    try:
        disco = psutil.disk_usage(os.path.abspath(os.sep))
        partes.append(f"disco con {disco.free // 2**30} gigas libres")
    except OSError:
        pass
    bateria = getattr(psutil, "sensors_battery", lambda: None)()
    if bateria:
        estado = "cargando" if bateria.power_plugged else "sin cargador"
        partes.append(f"batería al {bateria.percent:.0f} por ciento, {estado}")
    return "Tienes " + ", ".join(partes) + "."


def portapapeles():
    try:
        import pyperclip
        return pyperclip.paste() or ""
    except Exception:
        if ES_WINDOWS:
            r = _powershell("Get-Clipboard -Raw", timeout=10)
            return r.stdout or ""
        return ""


def plataforma():
    return sys.platform
