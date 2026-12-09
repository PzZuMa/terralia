"""EX-29 · trazabilidad por fila en las entidades de oficina.

Comprueba que las altas y ediciones guardan el usuario responsable y su
etiqueta, además de las fechas. El ledger sigue siendo la fuente de verdad de
la mutación; estas columnas permiten mostrar la autoría en las tablas.
"""

from __future__ import annotations

from oficina_soporte import (
    GESTOR_A,
    OPERADOR_A,
    auth,
    confirmar,
)

RUTA = "/api/oficina"


def test_alta_y_edicion_de_cliente_guardan_autor(client, escenario_oficina):
    headers = auth(escenario_oficina.a_operador_token)
    creada = client.post(
        f"{RUTA}/clientes",
        headers=headers,
        json={"item": {"nombre": "Cliente trazable"}},
    )
    assert creada.status_code == 200, creada.text
    item = creada.json()["item"]
    assert item["creadoPorId"] == str(OPERADOR_A)
    assert item["creadoPor"] == "operador-oficina"
    assert item["actualizadoPorId"] == str(OPERADOR_A)
    assert item["actualizadoPor"] == "operador-oficina"
    assert item["creadoEn"]
    assert item["actualizadoEn"]

    editada = client.put(
        f"{RUTA}/clientes/{item['id']}",
        headers=auth(escenario_oficina.a_gestor_token),
        json={"item": {"nombre": "Cliente trazable editado"}},
    )
    assert editada.status_code == 200, editada.text
    actualizada = editada.json()["item"]
    assert actualizada["creadoPorId"] == str(OPERADOR_A)
    assert actualizada["creadoPor"] == "operador-oficina"
    assert actualizada["actualizadoPorId"] == str(GESTOR_A)
    assert actualizada["actualizadoPor"] == "gestor-oficina"
    assert actualizada["creadoEn"] == item["creadoEn"]
    assert actualizada["actualizadoEn"] >= item["actualizadoEn"]


def test_tarea_guarda_autor_en_lectura_normalizada(client, escenario_oficina):
    creada = client.post(
        f"{RUTA}/tareas",
        headers=auth(escenario_oficina.a_operador_token),
        json={"item": {"titulo": "Tarea trazable", "estado": "pendiente"}},
    )
    assert creada.status_code == 200, creada.text
    tarea = creada.json()["item"]
    assert tarea["creadoPorId"] == str(OPERADOR_A)
    assert tarea["creadoPor"] == "operador-oficina"
    assert tarea["estado"] == "pendiente"

    editada = client.put(
        f"{RUTA}/tareas/{tarea['id']}",
        headers=auth(escenario_oficina.a_gestor_token),
        json={"item": {"estado": "en_curso"}},
    )
    assert editada.status_code == 200, editada.text
    actualizada = editada.json()["item"]
    assert actualizada["creadoPorId"] == str(OPERADOR_A)
    assert actualizada["actualizadoPorId"] == str(GESTOR_A)
    assert actualizada["actualizadoPor"] == "gestor-oficina"
    assert actualizada["estado"] == "en_curso"


def test_el_diario_conserva_autor_de_alta_y_ultima_edicion(client, escenario_oficina):
    headers = auth(escenario_oficina.a_operador_token)
    creada = client.post(
        f"{RUTA}/diarioobra",
        headers=headers,
        json={"item": {"texto": "Visita inicial", "tipo": "visita"}},
    )
    assert creada.status_code == 200, creada.text
    entrada = creada.json()["item"]
    assert entrada["creadoPorId"] == str(OPERADOR_A)
    assert entrada["creadoPor"] == "operador-oficina"
    assert entrada["actualizadoPorId"] == str(OPERADOR_A)

    editada = client.put(
        f"{RUTA}/diarioobra/{entrada['id']}",
        headers=auth(escenario_oficina.a_gestor_token),
        json={"item": {"texto": "Visita inicial revisada"}},
    )
    assert editada.status_code == 200, editada.text
    revisada = editada.json()["item"]
    assert revisada["creadoPorId"] == str(OPERADOR_A)
    assert revisada["creadoPor"] == "operador-oficina"
    assert revisada["actualizadoPorId"] == str(GESTOR_A)
    assert revisada["actualizadoPor"] == "gestor-oficina"


def test_acta_guarda_autor_de_consulta_y_pronunciamiento(client, escenario_oficina):
    headers = auth(escenario_oficina.a_gestor_token)
    assert (
        client.post(
            "/api/acta-evaluacion/consulta",
            headers=headers,
            json={"pregunta": "¿Se puede emitir?", "respuesta": "Sí"},
        ).status_code
        == 200
    )
    acta = client.get("/api/acta-evaluacion", headers=headers).json()["acta"]
    consulta = acta["consultas"][0]
    assert consulta["usuario"] == "gestor-oficina"
    assert consulta["usuarioId"] == str(GESTOR_A)

    pronunciamiento = client.post(
        "/api/acta-evaluacion/pronunciamiento",
        headers=headers,
        json={"pronunciamiento": "GO"},
    )
    assert pronunciamiento.status_code == 200, pronunciamiento.text
    assert pronunciamiento.json()["pronunciamiento"]["por"] == "gestor-oficina"
    assert pronunciamiento.json()["pronunciamiento"]["porId"] == str(GESTOR_A)


def test_economia_traza_plan_y_propuestas(client, escenario_oficina):
    headers = auth(escenario_oficina.a_gestor_token)
    guardado = client.put(
        "/api/economia",
        headers=headers,
        json={"economia": {"anyo": 2026}},
    )
    assert guardado.status_code == 200, guardado.text
    meta = guardado.json()["meta"]
    assert meta["creadoPorId"] == str(GESTOR_A)
    assert meta["creadoPor"] == "gestor-oficina"
    assert meta["actualizadoPorId"] == str(GESTOR_A)

    creada = client.post(
        "/api/economia/honorarios/propuestas",
        headers=headers,
        json={"item": {"titulo": "Propuesta trazable"}},
    )
    assert creada.status_code == 200, creada.text
    propuesta = creada.json()["propuesta"]
    assert propuesta["creadoPorId"] == str(GESTOR_A)
    assert propuesta["creadoPor"] == "gestor-oficina"

    # El cambio de estado también deja quién lo hizo.
    editada = client.put(
        f"/api/economia/honorarios/propuestas/{propuesta['id']}",
        headers=headers,
        json={"item": {"estado": "presentada"}},
    )
    assert editada.status_code == 200, editada.text
    revisada = editada.json()["propuesta"]
    assert revisada["actualizadoPorId"] == str(GESTOR_A)
    assert revisada["actualizadoPor"] == "gestor-oficina"


def test_borrar_con_gate_humano_sigue_funcionando(client, escenario_oficina):
    headers = auth(escenario_oficina.a_gestor_token)
    creada = client.post(
        f"{RUTA}/clientes",
        headers=headers,
        json={"item": {"nombre": "Se borra"}},
    ).json()["item"]
    respuesta = client.delete(
        f"{RUTA}/clientes/{creada['id']}",
        headers=confirmar(headers),
    )
    assert respuesta.status_code == 200, respuesta.text
