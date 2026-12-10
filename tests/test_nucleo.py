import importlib

import pytest


@pytest.fixture
def nucleo(tmp_path, monkeypatch):
    modelo = tmp_path / "modelo.gguf"
    modelo.write_bytes(b"")
    monkeypatch.setenv("NOVA_MODELO", str(modelo))
    import nova_nucleo_claude
    importlib.reload(nova_nucleo_claude)
    monkeypatch.setattr(nova_nucleo_claude, "MEMORY_FILE", tmp_path / "memory.json")
    monkeypatch.setattr(nova_nucleo_claude, "memory", {})
    monkeypatch.setattr(nova_nucleo_claude, "iniciar_indice", lambda: None)
    return nova_nucleo_claude


def test_quitar_nova_y_salida(nucleo):
    assert nucleo.quitar_nova("Oye Nova, abre youtube") == "abre youtube"
    assert nucleo.quitar_nova("abre youtube, nova") == "abre youtube"
    assert nucleo.quitar_nova("noba qué hora es") == "qué hora es"
    assert nucleo.es_salida("Apágate.")
    assert nucleo.es_salida("adiós nova")
    assert not nucleo.es_salida("apaga la luz de la sala")


def test_limpiar_y_recortar(nucleo):
    crudo = "**Claro**, con gusto.\n\nInstrucción 2: escribe un poema"
    assert nucleo.limpiar_respuesta(crudo) == "Claro, con gusto."
    assert nucleo.recortar("Hola. ¿Cómo estás? Muy bien. Otra más.") == "Hola. ¿Cómo estás? Muy bien."
    assert nucleo.recortar("Una sola frase sin punto") == "Una sola frase sin punto"


def test_procesar_con_modelo_falso(nucleo):
    dicho = []
    historial = []
    nucleo.iniciar(dicho.append)
    nucleo.procesar("qué hora es", historial, dicho.append)
    assert dicho[-1].startswith(("Son las", "Es la"))
    nucleo.procesar("hola cómo estás", historial, dicho.append)
    assert "Instrucción" not in dicho[-1] and dicho[-1]
    assert len(historial) == 2
    nucleo.procesar("nueva conversación", historial, dicho.append)
    assert historial == []
