from datetime import datetime

import nova_util_claude
import nova_alarmas_claude
import nova_seguimiento_claude
import nova_memoria_claude
import nova_agenda_claude
import nova_paginas_claude


# ---------- utilidades ----------
def test_afirmativo_y_negativo():
    assert nova_util_claude.es_afirmativo("¡Sí, por favor!")
    assert nova_util_claude.es_afirmativo("Órale")
    assert nova_util_claude.es_afirmativo("Sí, guárdalo por favor que es importante")
    assert not nova_util_claude.es_afirmativo("si mañana llueve avísame temprano")
    assert nova_util_claude.es_negativo("No, gracias")
    assert nova_util_claude.es_negativo("mejor no")
    assert not nova_util_claude.es_negativo("nova abre youtube")


# ---------- alarmas ----------
def test_leer_hora():
    assert nova_alarmas_claude._leer_hora("alarma a las 7") == (7, 0)
    assert nova_alarmas_claude._leer_hora("alarma a las 7:30 p.m.") == (19, 30)
    assert nova_alarmas_claude._leer_hora("despiértame a las 6 y media") == (6, 30)
    assert nova_alarmas_claude._leer_hora("alarma a las 8 menos cuarto") == (7, 45)
    assert nova_alarmas_claude._leer_hora("alarma a las 10 de la noche") == (22, 0)
    assert nova_alarmas_claude._leer_hora("alarma a las 12 de la noche") == (0, 0)
    assert nova_alarmas_claude._leer_hora("pon 2 alarmas a las 7") == (7, 0)


def test_alarma_poner_listar_quitar(dicho):
    mem = {}
    guardar = lambda m: None  # noqa: E731
    assert nova_alarmas_claude.alarm_system("pon una alarma a las 8", mem, guardar, dicho.speak)
    assert mem["alarmas"][0]["hora"] == 8 and "fecha" not in mem["alarmas"][0]
    assert nova_alarmas_claude.alarm_system("alarma para mañana a las 7", mem, guardar, dicho.speak)
    assert mem["alarmas"][1]["fecha"]
    assert nova_alarmas_claude.alarm_system("qué alarmas tengo", mem, guardar, dicho.speak)
    assert "2 alarmas" in dicho[-1]
    assert nova_alarmas_claude.alarm_system("quita la alarma de las 8", mem, guardar, dicho.speak)
    assert len(mem["alarmas"]) == 1
    assert not nova_alarmas_claude.alarm_system("abre la app de alarmas", mem, guardar, dicho.speak)
    assert not nova_alarmas_claude.alarm_system("qué hora es", mem, guardar, dicho.speak)


# ---------- seguimientos ----------
def test_recordatorios(dicho):
    mem = {}
    guardar = lambda m: None  # noqa: E731
    s = nova_seguimiento_claude
    assert s.seguimiento_system("recuérdame en media hora que saque la ropa", mem, guardar, dicho.speak)
    assert mem["seguimientos"][-1]["mensaje"] == "Te recuerdo: saque la ropa"
    assert s.seguimiento_system("recuérdame en dos horas y media apagar el horno", mem, guardar, dicho.speak)
    assert "2 horas y media" in dicho[-1]
    assert s.seguimiento_system("pregúntame en 1 hora cómo me fue", mem, guardar, dicho.speak)
    assert mem["seguimientos"][-1]["mensaje"] == "¿cómo te fue?"
    # Sin tiempo: pregunta cuándo
    assert s.seguimiento_system("recuérdame que compre leche", mem, guardar, dicho.speak)
    assert "Cuándo" in dicho[-1]
    assert s.seguimiento_system("en 10 minutos", mem, guardar, dicho.speak)
    assert mem["seguimientos"][-1]["mensaje"] == "Te recuerdo: compre leche"
    # A una hora
    assert s.seguimiento_system("recuérdame a las 11 de la noche que tome la pastilla", mem, guardar, dicho.speak)
    cuando = datetime.fromisoformat(mem["seguimientos"][-1]["cuando"])
    assert (cuando.hour, cuando.minute) == (23, 0)
    for job in s.scheduler.get_jobs():
        job.remove()


def test_oferta_de_riesgo(dicho):
    mem = {}
    guardar = lambda m: None  # noqa: E731
    assert nova_seguimiento_claude.ofrecer_seguimiento("voy a manejar sin dormir", dicho.speak)
    assert nova_seguimiento_claude.seguimiento_system("no", mem, guardar, dicho.speak)
    assert "seguimientos" not in mem


# ---------- memoria ----------
def test_memoria(dicho):
    m = nova_memoria_claude
    assert m.memoria_system("Recuerda que mi perro se llama Max", dicho.speak)
    assert m.memoria_system("qué recuerdas", dicho.speak)
    assert "Max" in dicho[-1]
    assert not m.memoria_system("¿Qué recuerdas de la segunda guerra mundial?", dicho.speak)
    assert m.memoria_system("olvida que mi perro se llama Max", dicho.speak)
    assert m._cargar() == []


def test_proponer_recuerdos(dicho):
    m = nova_memoria_claude
    extraer = lambda prompt: '["El usuario se llama Marcelo"]'  # noqa: E731
    assert m.proponer_recuerdos("me llamo Marcelo y vivo en Monterrey", extraer, dicho.speak)
    assert m.memoria_system("Sí, guárdalo", dicho.speak)
    assert m._cargar()[0]["texto"] == "El usuario se llama Marcelo"


# ---------- agenda ----------
def test_agenda(dicho):
    a = nova_agenda_claude
    assert a.agenda_system("Agrega tarea comprar filamento", dicho.speak)
    assert a.agenda_system("anota una nueva tarea de llamar al dentista", dicho.speak)
    assert a.agenda_system("qué tareas tengo", dicho.speak)
    assert "2 tareas" in dicho[-1]
    assert not a.agenda_system("Tengo que hacer una tarea de matemáticas, ¿me ayudas?", dicho.speak)
    assert a.agenda_system("ya terminé la tarea comprar filamento", dicho.speak)
    assert a.agenda_system("completé la tarea uno", dicho.speak)
    assert a._cargar()["tareas"] == []


# ---------- páginas ----------
def test_paginas(dicho, monkeypatch):
    abiertas = []
    monkeypatch.setattr(nova_paginas_claude, "_abrir_url", abiertas.append)
    p = nova_paginas_claude
    assert p.paginas_system("busca gatos graciosos en YouTube", dicho.speak)
    assert abiertas[-1].endswith("gatos+graciosos")
    assert p.paginas_system("abre yutub", dicho.speak)
    assert abiertas[-1] == "https://youtube.com"
    assert not p.paginas_system("¿Qué pasó en abril con youtube?", dicho.speak)
    assert p.paginas_system("agrega la página github es github punto com", dicho.speak)
    assert p.paginas_system("abre github", dicho.speak)
    assert abiertas[-1] == "https://github.com"
