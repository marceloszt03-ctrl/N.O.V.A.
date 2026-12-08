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
    p = palabras(texto)
    if not p:
        return False
    junto = " ".join(p)
    return any(junto == o or junto.startswith(o + " ") for o in opciones)


def es_afirmativo(texto):
    """True para "sí", "sí, por favor", "Dale.", "órale pues"..."""
    return _empieza_con(texto, AFIRMATIVAS)


def es_negativo(texto):
    """True para "no", "No, gracias", "mejor no", "cancela"..."""
    return _empieza_con(texto, NEGATIVAS)
