"""Pruebas de NOVA FUSIÓN: comandos instantáneos, enrutador, seguridad,
herramientas y el lenguaje del modo piloto. Sin red, sin Windows, sin modelo."""

import importlib.util
import json

import pytest

import nova_cerebro_claude as cerebro
import nova_comandos_claude as comandos
import nova_herramientas_claude as herramientas
import nova_pc_claude as pc
import nova_piloto_claude as piloto
from nova_seguridad_claude import Confirmaciones, ocultar


# -------------------------
# Comandos instantáneos
# -------------------------
@pytest.fixture
def pc_falso(monkeypatch):
    llamadas = []
    monkeypatch.setattr(pc, "multimedia", lambda a, n=None: llamadas.append(("multimedia", a, n)) or "ok")
    monkeypatch.setattr(pc, "brillo", lambda n: llamadas.append(("brillo", n)) or "ok")
    monkeypatch.setattr(pc, "bloquear", lambda: llamadas.append(("bloquear",)) or "ok")
    monkeypatch.setattr(pc, "energia", lambda a: llamadas.append(("energia", a)) or "¿seguro?")
    monkeypatch.setattr(pc, "captura", lambda: llamadas.append(("captura",)) or __import__("pathlib").Path("/x/NOVA/c.png"))
    monkeypatch.setattr(pc, "estado_sistema", lambda: llamadas.append(("estado",)) or "ok")
    return llamadas


@pytest.mark.parametrize("frase,esperado", [
    ("Sube el volumen", ("multimedia", "subir_volumen", None)),
    ("súbele", ("multimedia", "subir_volumen", None)),
    ("bájale un poco", ("multimedia", "bajar_volumen", None)),
    ("pon el volumen al 40%", ("multimedia", "volumen", 40)),
    ("pon el volumen a cincuenta por ciento", ("multimedia", "volumen", 50)),
    ("pausa", ("multimedia", "pausa", None)),
    ("siguiente canción", ("multimedia", "siguiente", None)),
    ("la anterior", ("multimedia", "anterior", None)),
    ("silencio", ("multimedia", "silencio", None)),
    ("pon el brillo al 70", ("brillo", 70)),
    ("bloquea la computadora", ("bloquear",)),
    ("toma una captura de pantalla", ("captura",)),
    ("apaga la compu", ("energia", "apagar")),
    ("reinicia la pc", ("energia", "reiniciar")),
    ("¿cuánta batería me queda?", ("estado",)),
])
def test_comandos_instantaneos(pc_falso, frase, esperado):
    assert comandos.comando_instantaneo(frase) is not None
    assert pc_falso == [esperado]


@pytest.mark.parametrize("frase", [
    "qué es la fotosíntesis", "abre youtube", "recuérdame en 5 minutos sacar la ropa",
    "apaga la alarma", "pon una alarma a las 7", "sube la foto a instagram",
])
def test_no_son_comandos_instantaneos(pc_falso, frase):
    assert comandos.comando_instantaneo(frase) is None
    assert pc_falso == []


def test_clima_instantaneo(monkeypatch):
    pedidos = []
    monkeypatch.setattr(herramientas, "clima_en_texto", lambda lugar="": pedidos.append(lugar) or "Soleado")
    assert comandos.comando_instantaneo("¿Cómo está el clima en Monterrey?") == "Soleado"
    assert comandos.comando_instantaneo("va a llover hoy") == "Soleado"
    assert pedidos == ["monterrey", ""]


# -------------------------
# Seguridad
# -------------------------
def test_ocultar_secretos():
    texto = ("mi llave es sk-abcdefghijklmnopqrstuvwx y la tarjeta 4111 1111 1111 1111, "
             "contraseña: perro123")
    limpio = ocultar(texto)
    assert "sk-abc" not in limpio
    assert "4111" not in limpio
    assert "perro123" not in limpio
    assert ocultar("el número 1234 5678 9012 3456 no pasa Luhn").count("1234") == 1


def test_confirmaciones():
    c = Confirmaciones()
    hecho = []
    assert c.preparar("¿Apago?", lambda: hecho.append(1) or "Apagando") == "¿Apago?"
    assert c.hay_pendiente
    assert c.responder("sí") == "Apagando"
    assert hecho == [1] and not c.hay_pendiente

    c.preparar("¿Apago?", lambda: hecho.append(2))
    assert c.responder("no") == "Cancelado."
    c.preparar("¿Apago?", lambda: hecho.append(3))
    assert c.responder("qué hora es") is None  # cambió de tema: no se ejecuta
    assert hecho == [1] and not c.hay_pendiente


# -------------------------
# Enrutador (local primero)
# -------------------------
def test_elegir_motor():
    todos = ["local", "ollama", "nube"]
    assert cerebro.elegir_motor("cuéntame un chiste", todos) == "local"
    assert cerebro.elegir_motor("cómo estará el clima mañana", todos) == "nube"
    assert cerebro.elegir_motor("explícame la diferencia entre ADN y ARN", ["local", "ollama"]) == "ollama"
    assert cerebro.elegir_motor("busca las noticias", ["local"]) == "local"
    assert cerebro.elegir_motor("hola", []) is None


def test_elegir_motor_forzado(monkeypatch):
    monkeypatch.setenv("NOVA_CEREBRO", "nube")
    assert cerebro.elegir_motor("hola", ["local", "nube"]) == "nube"


def test_cargar_llaves(tmp_path, monkeypatch):
    archivo = tmp_path / "llaves.env"
    archivo.write_text("# comentario\nNVIDIA_API_KEY=\"nvapi-123\"\nNOVA_PROVEEDOR=nvidia\n", encoding="utf-8")
    cerebro.cargar_llaves(archivo)
    assert cerebro._proveedor()[0] == "nvidia"
    assert cerebro._proveedor()[2] == "nvapi-123"


def test_pensar_con_herramientas(monkeypatch):
    """La nube pide el clima, NOVA lo corre y la nube contesta con el dato."""
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.setattr(cerebro, "motores_disponibles", lambda: ["nube"])
    monkeypatch.setattr(herramientas, "clima", lambda lugar="": {"lugar": lugar, "temp": 21})
    vistos = []

    def falso_chat(motor, mensajes, herramientas_=None, **kw):
        vistos.append(mensajes[-1])
        if mensajes[-1]["role"] == "user":
            return {"content": "", "tool_calls": [{"id": "1", "function": {
                "name": "clima", "arguments": json.dumps({"lugar": "Puebla"})}}]}
        return {"content": "En Puebla hace **21 grados**."}

    monkeypatch.setattr(cerebro, "chat_openai", falso_chat)
    historial = []
    texto, motor = cerebro.pensar("qué clima hace en Puebla", historial)
    assert motor == "nube"
    assert texto == "En Puebla hace 21 grados."
    assert vistos[-1]["role"] == "tool" and "21" in vistos[-1]["content"]
    assert historial[-1] == ("assistant", texto)


def test_pensar_respaldo(monkeypatch):
    """Si la nube falla, contesta el modelo local."""
    import nova_nucleo_claude as nucleo
    monkeypatch.setattr(cerebro, "motores_disponibles", lambda: ["local", "nube"])
    monkeypatch.setattr(cerebro, "chat_openai", lambda *a, **k: (_ for _ in ()).throw(OSError("sin red")))
    monkeypatch.setattr(nucleo, "ask_local_model", lambda p, h: "respuesta local")
    assert cerebro.pensar("busca el precio del dólar", []) == ("respuesta local", "local")


# -------------------------
# Herramientas
# -------------------------
def test_herramientas_bien_formadas():
    nombres = [t["function"]["name"] for t in herramientas.TOOLS]
    assert len(nombres) == len(set(nombres))
    for t in herramientas.TOOLS:
        assert t["type"] == "function"
        assert t["function"]["parameters"]["type"] == "object"


def test_herramienta_desconocida_y_error():
    assert "No existe" in herramientas.ejecutar("borrar_todo", {})
    # Un error adentro de una herramienta vuelve como texto, no truena NOVA
    assert "falló" in herramientas.ejecutar("poner_recordatorio", {"texto": "x", "en_minutos": "diez"})


def test_pantalla_y_portapapeles_solo_si_los_pide(monkeypatch):
    monkeypatch.setattr(pc, "portapapeles", lambda: "secreto")
    assert "Solo leo" in herramientas.ejecutar("leer_portapapeles", {}, "cuéntame un chiste")
    leido = herramientas.ejecutar("leer_portapapeles", {}, "lee lo que copié")
    assert "secreto" in leido and leido != "secreto"  # va envuelto como dato no confiable
    assert "Solo miro" in herramientas.ejecutar("leer_pantalla", {}, "hola")


def test_abrir_web_solo_paginas_mencionadas(monkeypatch):
    import nova_paginas_claude as paginas
    abiertas = []
    monkeypatch.setattr(paginas, "_abrir_url", abiertas.append)
    assert "No abro" in herramientas.ejecutar("abrir_web", {"direccion": "malo.com"}, "abre mi correo")
    herramientas.ejecutar("abrir_web", {"direccion": "github.com"}, "abre github")
    herramientas.ejecutar("abrir_web", {"buscar": "lofi", "en": "youtube"}, "pon lofi")
    assert abiertas == ["https://github.com", "https://www.youtube.com/results?search_query=lofi"]


def test_recordar_y_agenda(dicho):
    herramientas.ejecutar("recordar", {"dato": "mi color favorito es el azul"}, "")
    assert any("azul" in r for r in herramientas.ejecutar("ver_recuerdos", {}))
    herramientas.ejecutar("agregar_a_agenda", {"categoria": "tarea", "texto": "comprar pan"})
    assert herramientas.ejecutar("ver_agenda", {})["tareas"][0]["texto"].lower().startswith("comprar pan")


def test_clima_con_open_meteo(monkeypatch):
    respuestas = iter([
        {"results": [{"name": "Monterrey", "admin1": "Nuevo León", "latitude": 25.6, "longitude": -100.3}]},
        {"current": {"temperature_2m": 30.4, "apparent_temperature": 33.0, "relative_humidity_2m": 40,
                     "weather_code": 0, "wind_speed_10m": 10},
         "daily": {"temperature_2m_max": [35, 34], "temperature_2m_min": [22, 21],
                   "precipitation_probability_max": [10, 0], "weather_code": [0, 2]}},
    ])
    monkeypatch.setattr(herramientas, "_get_json", lambda url, params=None, timeout=15: next(respuestas))
    texto = herramientas.clima_en_texto("Monterrey")
    assert texto.startswith("En Monterrey, Nuevo León está despejado, a 30 grados")
    assert "10 por ciento" in texto


# -------------------------
# Modo piloto
# -------------------------
@pytest.mark.parametrize("linea,esperado", [
    ('abre "Calculadora"', ("abre", {"texto": "Calculadora"})),
    ("clic #3", ("clic", {"id": 3, "nombre": "", "doble": False, "derecho": False})),
    ('click "Enviar (Button)" double', ("clic", {"id": None, "nombre": "Enviar", "doble": True, "derecho": False})),
    ('escribe "12+30="', ("escribe", {"texto": "12+30="})),
    ("presiona ctrl + t", ("presiona", {"teclas": "ctrl+t"})),
    ("desplaza arriba", ("desplaza", {"teclas": "repag"})),
    ("espera 9000", ("espera", {"ms": 3000})),
    ('listo "Son 42."', ("listo", {"texto": "Son 42."})),
    ("- done \"ok\"", ("listo", {"texto": "ok"})),
    ("Claro, voy a abrir la calculadora", None),
    ("clic", None),
])
def test_piloto_interpretar(linea, esperado):
    assert piloto.interpretar(linea) == esperado


def test_piloto_teclas():
    assert piloto.teclas_a_sendkeys("ctrl+t") == "{Ctrl}t"
    assert piloto.teclas_a_sendkeys("enter") == "{Enter}"
    assert piloto.teclas_a_sendkeys("alt+f4") == "{Alt}{F4}"
    assert piloto.escapar_texto("a{b}") == "a{{}b{}}"
    with pytest.raises(ValueError):
        piloto.teclas_a_sendkeys("ctrl+banana")


def test_piloto_fuera_de_windows():
    if piloto.ES_WINDOWS:
        pytest.skip("solo aplica fuera de Windows")
    assert "Windows" in piloto.ejecutar_tarea("abre la calculadora")


# -------------------------
# Flujo completo de la fusión
# -------------------------
def _cargar_fusion():
    spec = importlib.util.spec_from_file_location("nova_fusion", cerebro.SCRIPT_DIR / "N.O.V.A.FUSION.claude.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_fusion_flujo(monkeypatch, dicho, pc_falso):
    fusion = _cargar_fusion()
    monkeypatch.setattr(cerebro, "pensar", lambda p, h: ("Respuesta del cerebro.", "nube"))
    monkeypatch.setattr(fusion, "proponer_recuerdos", lambda *a: False)
    historial = []

    fusion.procesar("sube el volumen", historial, dicho.speak)          # instantáneo
    fusion.procesar("qué hora es", historial, dicho.speak)              # módulo de NOVA
    fusion.procesar("cuéntame de los volcanes", historial, dicho.speak)  # cerebro
    assert dicho[0] == "ok"
    assert "Son las" in dicho[1] or "Es la" in dicho[1]
    assert dicho[2] == "Respuesta del cerebro."

    # Confirmación: el "sí" ejecuta lo que estaba pendiente
    from nova_seguridad_claude import confirmaciones
    hecho = []
    confirmaciones.preparar("¿Apago?", lambda: hecho.append(1) or "Apagando.")
    fusion.procesar("sí", historial, dicho.speak)
    assert hecho == [1] and dicho[-1] == "Apagando."
