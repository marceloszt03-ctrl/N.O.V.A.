"""
Lectura y escritura segura de los archivos .json de NOVA.

Por qué existe:
- Antes cada módulo escribía su .json directo encima del anterior. Si el programa
  se cerraba a la mitad de una escritura (o OneDrive tenía el archivo bloqueado),
  el .json quedaba dañado y NOVA ya no arrancaba (json.load fallaba).
- Ahora se escribe primero a un archivo temporal y luego se reemplaza de golpe:
  o queda el archivo viejo completo, o el nuevo completo; nunca uno a medias.
- Si un .json ya está dañado, se aparta como "<nombre>.danado" (para no perder
  nada) y NOVA arranca con datos vacíos en vez de cerrarse con error.
- Un candado evita que dos hilos (por ejemplo, una alarma sonando mientras tú
  hablas) escriban el mismo archivo al mismo tiempo.
"""

import os
import copy
import json
import time
import tempfile
import threading
from pathlib import Path

_candado = threading.RLock()


def cargar_json(ruta, defecto):
    """Lee un .json. Si no existe regresa una copia de `defecto`; si está dañado,
    lo aparta como .danado, avisa y regresa una copia de `defecto`."""
    ruta = Path(ruta)
    with _candado:
        if not ruta.exists():
            return copy.deepcopy(defecto)
        try:
            with open(ruta, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError) as error:
            danado = ruta.with_name(ruta.name + ".danado")
            try:
                os.replace(ruta, danado)
                print(f"[aviso] {ruta.name} estaba dañado ({error}). "
                      f"Lo guardé como {danado.name} y empecé de cero.")
            except OSError:
                print(f"[aviso] No pude leer {ruta.name}: {error}")
            return copy.deepcopy(defecto)


def guardar_json(ruta, datos):
    """Guarda `datos` en `ruta` sin riesgo de dejar el archivo a medias."""
    ruta = Path(ruta)
    with _candado:
        fd, temporal = tempfile.mkstemp(dir=ruta.parent, prefix=ruta.name + ".",
                                        suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(datos, f, indent=4, ensure_ascii=False)
            # OneDrive o el antivirus a veces bloquean el archivo un instante:
            # se reintenta unas veces antes de rendirse.
            for intento in range(5):
                try:
                    os.replace(temporal, ruta)
                    return
                except PermissionError:
                    if intento == 4:
                        raise
                    time.sleep(0.2)
        finally:
            if os.path.exists(temporal):
                os.remove(temporal)
