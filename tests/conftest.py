"""
Configuración de las pruebas: NOVA se prueba sin modelo, sin micrófono y sin
bocinas. tests/falsos/ tiene versiones de mentira de llama_cpp, pygame,
edge_tts y speech_recognition. Los .json se guardan en una carpeta temporal,
así las pruebas nunca tocan tus recuerdos ni tu agenda reales.
"""

import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "tests" / "falsos"))
sys.path.insert(0, str(RAIZ))


@pytest.fixture(autouse=True)
def archivos_temporales(tmp_path, monkeypatch):
    import nova_memoria
    import nova_agenda
    import nova_paginas
    monkeypatch.setattr(nova_memoria, "RECUERDOS_FILE", tmp_path / "recuerdos.json")
    monkeypatch.setattr(nova_memoria, "MEMORY_VIEJA", tmp_path / "memory.json")
    monkeypatch.setattr(nova_agenda, "AGENDA_FILE", tmp_path / "agenda.json")
    monkeypatch.setattr(nova_paginas, "PAGINAS_FILE", tmp_path / "paginas.json")
    monkeypatch.setattr(nova_paginas, "_abrir_url", lambda url: None)
    yield


@pytest.fixture
def dicho():
    """Lista donde se juntan las frases que NOVA 'dice'."""
    class Frases(list):
        def speak(self, texto):
            self.append(texto)
    return Frases()
