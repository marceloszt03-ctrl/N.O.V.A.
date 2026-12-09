"""
Utilidades de texto compartidas por todos los módulos de NOVA.

Antes cada módulo tenía su propia copia de _normalizar() (seis copias casi
iguales). Ahora viven aquí, así un arreglo sirve para todos.
"""

import re
import unicodedata

AFIRMATIVAS = {
    "si", "sip", "simon", "dale", "claro", "ok", "okay", "va", "orale",
    "hazlo", "adelante", "guardalo", "ejecutalo", "porfa", "afirmativo",
    "por favor", "de acuerdo", "esta bien", "correcto", "andale",
}
NEGATIVAS = {
    "no", "nel", "nop", "nope", "cancela", "cancelar", "olvidalo", "dejalo",
    "mejor no", "negativo", "para nada", "ni modo",
}


def normalizar(texto):
    """Minúsculas y sin acentos ("Qué" -> "que"). Conserva la puntuación,
    porque algunos módulos la necesitan (ej. "github.com")."""
    texto = unicodedata.normalize("NFD", str(texto).lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip()


def palabras(texto):
    """Lista de palabras normalizadas, sin signos: "¡Sí, por favor!" ->
    ["si", "por", "favor"]."""
    return re.findall(r"[a-z0-9ñ]+", normalizar(texto))


def _empieza_con(texto, opciones):
    """True si la respuesta es la palabra sola ("sí") o empieza con ella y es
    corta ("sí, por favor", "claro que sí"). En frases largas se pide una pausa
    (coma o punto) después, para que "si mañana llueve avísame" NO cuente."""
    p = palabras(texto)
    if not p:
        return False
    junto = " ".join(p)
    for o in opciones:
        if junto == o:
            return True
        if junto.startswith(o + " "):
            if len(p) <= 4:
                return True
            n = len(o.split())
            primeras = re.match(r"\W*" + r"\W+".join([r"\w+"] * n) + r"\s*[,.;!]", normalizar(texto))
            if primeras:
                return True
    return False


def es_afirmativo(texto):
    """True para "sí", "sí, por favor", "Dale.", "órale pues"..."""
    return _empieza_con(texto, AFIRMATIVAS)


def es_negativo(texto):
    """True para "no", "No, gracias", "mejor no", "cancela"..."""
    return _empieza_con(texto, NEGATIVAS)
