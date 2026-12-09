"""Especificación ejecutable de EX-06 · Tareas, Lecciones, Peritaciones y Apuntes.

Derivación clean-room de la fuente anterior (no se copia código):

* Forma de respuesta de ``/api/oficina/<colección>``: lista ``{ok, items}``,
  alta y edición ``{ok, item}``, borrado ``{ok}``; id inexistente o malformado
  → 404 ``ITEM_NO_EXISTE``; el PUT fusiona preservando ``id`` y ``creadoEn``.
* Campos y obligatorios de los esquemas de formulario de la oficina:
  * tarea: ``titulo`` obligatorio; ``vence``, ``expedienteId``, ``estado`` y
    ``notas`` opcionales. El booleano antiguo ``hecha`` se conserva: ``estado``
    es el campo canónico y ambos se sincronizan al escribir; una tarea antigua
    con ``hecha:true`` y sin ``estado`` se lee como hecha.
  * lección: ``fecha``, ``titulo`` y ``detalle`` obligatorios; ``ambito``,
    ``expedienteId`` y ``aplicada`` opcionales.
  * peritación: ``fecha`` obligatoria; el resto opcionales (``tipo``,
    ``cliente``, ``expedienteId``, ``elemento``, ``hipotesis``, ``hallazgos``,
    ``causa`` y ``estado``).
  * apunte: ``fecha``, ``tipo``, ``concepto`` e ``importe`` obligatorios;
    ``categoria`` y ``expedienteId`` opcionales. ``importe`` es numérico
    (NUMERIC en la base, nunca float).
* No se inventan unicidad ni listas cerradas de tipo/estado/ámbito: los
  formularios del legacy las ofrecían en un ``<select>``, pero el servidor no
  las validaba.
* Validación cruzada: ``expedienteId`` debe existir en el asiento de la sesión
  en las cuatro colecciones; inexistente y ajeno dan el mismo 404
  ``EXPEDIENTE_NO_EXISTE``. Un UUID malformado es 422.
* Acción «→ Tarea» de Lecciones: crea la tarea con
  ``titulo = 'Aplicar lección: ' + titulo[:60]``, ``estado: 'pendiente'``,
  ``expedienteId`` y ``notas = detalle``, y marca la lección ``aplicada: true``.
  Se porta como una única operación de servidor (dos escrituras atómicas): la
  lógica de negocio no se duplica en el cliente.
* Búsqueda: se rellenan los huecos del orden del legacy con Peritaciones
  (cliente, elemento), Tareas (titulo, estado) y Lecciones (titulo, ambito);
  Apuntes **no** entra en la búsqueda.
* Tope de 3 MB por ítem (413 ``ITEM_DEMASIADO_GRANDE``).
"""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from oficina_soporte import ASIENTO_A, auth, confirmar
from sqlalchemy import text

from app.database.base import engine

TABLAS_EX06 = ("tareas", "lecciones", "peritaciones", "apuntes")


def _crear(client, token: str, coleccion: str, item: dict):
    return client.post(
        f"/api/oficina/{coleccion}", json={"item": item}, headers=auth(token)
    )


def _listar(client, token: str, coleccion: str):
    return client.get(f"/api/oficina/{coleccion}", headers=auth(token))


def _actualizar(client, token: str, coleccion: str, item_id: str, item: dict):
    return client.put(
        f"/api/oficina/{coleccion}/{item_id}",
        json={"item": item},
        headers=auth(token),
    )


def _borrar(client, token: str | None, coleccion: str, item_id: str, confirmado=True):
    headers = auth(token) if token else {}
    if confirmado:
        headers = confirmar(headers)
    return client.delete(f"/api/oficina/{coleccion}/{item_id}", headers=headers)


def _instante(valor: str) -> datetime:
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


def _expediente(client, token: str, ref: str = "2026-600", titulo: str = "Base") -> str:
    respuesta = _crear(client, token, "expedientes", {"ref": ref, "titulo": titulo})
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]["id"]


def _payload(coleccion: str, expediente_id: str) -> dict:
    return {
        "tareas": {
            "titulo": "Revisar estructura",
            "vence": "2026-09-01",
            "expedienteId": expediente_id,
            "estado": "pendiente",
            "notas": "Llamar al contratista",
        },
        "lecciones": {
            "fecha": "2026-01-04",
            "titulo": "Verificar replanteo antes de cimentar",
            "detalle": "El replanteo se hizo tarde",
            "ambito": "técnica",
            "expedienteId": expediente_id,
            "aplicada": False,
        },
        "peritaciones": {
            "fecha": "2026-01-03",
            "tipo": "patología",
            "cliente": "Comunidad Mar 3",
            "expedienteId": expediente_id,
            "elemento": "forjado",
            "hipotesis": "Humedad ascendente",
            "hallazgos": "Fisuras en el forjado",
            "causa": "Capilaridad",
            "estado": "borrador",
        },
        "apuntes": {
            "fecha": "2026-02-01",
            "tipo": "gasto",
            "categoria": "software/suscripciones",
            "concepto": "Suscripción mensual",
            "importe": 49.9,
            "expedienteId": expediente_id,
        },
    }[coleccion]


# ---------------------------------------------------------------------------
# CRUD y forma de respuesta
# ---------------------------------------------------------------------------


def test_crud_tareas_forma_legacy(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar(client, token, "tareas")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(client, token, "tareas", _payload("tareas", expediente))
    assert creada.status_code == 200
    cuerpo = creada.json()
    assert cuerpo["ok"] is True
    item = cuerpo["item"]
    uuid.UUID(item["id"])
    assert item["titulo"] == "Revisar estructura"
    assert item["vence"] == "2026-09-01"
    assert item["expedienteId"] == expediente
    assert item["estado"] == "pendiente"
    assert item["hecha"] is False
    assert item["notas"] == "Llamar al contratista"
    assert _instante(item["creadoEn"]).tzinfo is not None
    assert _instante(item["actualizadoEn"]).tzinfo is not None
    assert "asiento_id" not in item and "asientoId" not in item

    listado = _listar(client, token, "tareas")
    assert [fila["id"] for fila in listado.json()["items"]] == [item["id"]]

    # El PUT fusiona y preserva id/creadoEn, como el CRUD genérico del legacy.
    editada = _actualizar(
        client,
        token,
        "tareas",
        item["id"],
        {
            "id": str(uuid.uuid4()),
            "creadoEn": "2000-01-01T00:00:00Z",
            "titulo": "Revisar estructura corregida",
            "vence": None,
        },
    )
    assert editada.status_code == 200
    actualizada = editada.json()["item"]
    assert actualizada["id"] == item["id"]
    assert actualizada["creadoEn"] == item["creadoEn"]
    assert actualizada["titulo"] == "Revisar estructura corregida"
    assert actualizada["vence"] is None
    assert actualizada["notas"] == "Llamar al contratista"
    assert _instante(actualizada["actualizadoEn"]) >= _instante(item["actualizadoEn"])

    sin_gate = _borrar(client, token, "tareas", item["id"], confirmado=False)
    assert sin_gate.status_code == 428
    assert sin_gate.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert len(_listar(client, token, "tareas").json()["items"]) == 1

    borrada = _borrar(client, token, "tareas", item["id"])
    assert borrada.status_code == 200
    assert borrada.json() == {"ok": True}
    assert _listar(client, token, "tareas").json()["items"] == []

    fantasma = _borrar(client, token, "tareas", item["id"])
    assert fantasma.status_code == 404
    assert fantasma.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

    malformada = _actualizar(
        client, token, "tareas", "no-es-un-uuid", {"notas": "x"}
    )
    assert malformada.status_code == 404
    assert malformada.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}


def test_crud_lecciones_forma_legacy(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar(client, token, "lecciones")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(client, token, "lecciones", _payload("lecciones", expediente))
    assert creada.status_code == 200
    item = creada.json()["item"]
    uuid.UUID(item["id"])
    assert item["fecha"] == "2026-01-04"
    assert item["titulo"] == "Verificar replanteo antes de cimentar"
    assert item["detalle"] == "El replanteo se hizo tarde"
    assert item["ambito"] == "técnica"
    assert item["expedienteId"] == expediente
    assert item["aplicada"] is False
    assert _instante(item["creadoEn"]).tzinfo is not None

    editada = _actualizar(
        client, token, "lecciones", item["id"], {"aplicada": True}
    )
    assert editada.status_code == 200
    assert editada.json()["item"]["aplicada"] is True
    assert editada.json()["item"]["titulo"] == item["titulo"]

    assert _borrar(client, token, "lecciones", item["id"], False).status_code == 428
    assert _borrar(client, token, "lecciones", item["id"]).status_code == 200
    assert _borrar(client, token, "lecciones", item["id"]).status_code == 404


def test_crud_peritaciones_forma_legacy(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar(client, token, "peritaciones")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(
        client, token, "peritaciones", _payload("peritaciones", expediente)
    )
    assert creada.status_code == 200
    item = creada.json()["item"]
    uuid.UUID(item["id"])
    assert item["fecha"] == "2026-01-03"
    assert item["tipo"] == "patología"
    assert item["cliente"] == "Comunidad Mar 3"
    assert item["expedienteId"] == expediente
    assert item["elemento"] == "forjado"
    assert item["hipotesis"] == "Humedad ascendente"
    assert item["hallazgos"] == "Fisuras en el forjado"
    assert item["causa"] == "Capilaridad"
    assert item["estado"] == "borrador"
    assert _instante(item["creadoEn"]).tzinfo is not None

    editada = _actualizar(
        client, token, "peritaciones", item["id"], {"estado": "emitido"}
    )
    assert editada.status_code == 200
    assert editada.json()["item"]["estado"] == "emitido"
    assert editada.json()["item"]["elemento"] == "forjado"

    assert _borrar(client, token, "peritaciones", item["id"], False).status_code == 428
    assert _borrar(client, token, "peritaciones", item["id"]).status_code == 200
    assert _borrar(client, token, "peritaciones", item["id"]).status_code == 404


def test_crud_apuntes_forma_legacy(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar(client, token, "apuntes")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(client, token, "apuntes", _payload("apuntes", expediente))
    assert creada.status_code == 200
    item = creada.json()["item"]
    uuid.UUID(item["id"])
    assert item["fecha"] == "2026-02-01"
    assert item["tipo"] == "gasto"
    assert item["categoria"] == "software/suscripciones"
    assert item["concepto"] == "Suscripción mensual"
    assert item["importe"] == 49.9
    assert item["expedienteId"] == expediente
    assert _instante(item["creadoEn"]).tzinfo is not None

    editada = _actualizar(
        client, token, "apuntes", item["id"], {"importe": 60.25, "categoria": None}
    )
    assert editada.status_code == 200
    assert editada.json()["item"]["importe"] == 60.25
    assert editada.json()["item"]["categoria"] is None
    assert editada.json()["item"]["concepto"] == "Suscripción mensual"

    assert _borrar(client, token, "apuntes", item["id"], False).status_code == 428
    assert _borrar(client, token, "apuntes", item["id"]).status_code == 200
    assert _borrar(client, token, "apuntes", item["id"]).status_code == 404


def test_altas_minimas_solo_con_obligatorios(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    tarea = _crear(client, token, "tareas", {"titulo": "Solo título"})
    assert tarea.status_code == 200
    datos = tarea.json()["item"]
    assert datos["vence"] is None
    assert datos["expedienteId"] is None
    assert datos["notas"] is None
    assert datos["estado"] == "pendiente"
    assert datos["hecha"] is False

    peritacion = _crear(client, token, "peritaciones", {"fecha": "2026-01-03"})
    assert peritacion.status_code == 200
    datos = peritacion.json()["item"]
    for campo in (
        "tipo",
        "cliente",
        "expedienteId",
        "elemento",
        "hipotesis",
        "hallazgos",
        "causa",
        "estado",
    ):
        assert datos[campo] is None, campo

    leccion = _crear(
        client,
        token,
        "lecciones",
        {"fecha": "2026-01-04", "titulo": "L", "detalle": "D"},
    )
    assert leccion.status_code == 200
    datos = leccion.json()["item"]
    assert datos["ambito"] is None
    assert datos["expedienteId"] is None
    assert datos["aplicada"] is False

    apunte = _crear(
        client,
        token,
        "apuntes",
        {
            "fecha": "2026-02-01",
            "tipo": "ingreso",
            "concepto": "Honorarios",
            "importe": 1000,
        },
    )
    assert apunte.status_code == 200
    datos = apunte.json()["item"]
    assert datos["categoria"] is None
    assert datos["expedienteId"] is None


@pytest.mark.parametrize(
    ("coleccion", "item"),
    [
        ("tareas", {}),
        ("tareas", {"titulo": ""}),
        ("tareas", {"titulo": "   "}),
        ("tareas", {"titulo": None}),
        ("lecciones", {}),
        ("lecciones", {"titulo": "L", "detalle": "D"}),
        ("lecciones", {"fecha": "2026-01-04", "detalle": "D"}),
        ("lecciones", {"fecha": "2026-01-04", "titulo": "L"}),
        ("lecciones", {"fecha": "2026-01-04", "titulo": "  ", "detalle": "D"}),
        ("lecciones", {"fecha": "2026-01-04", "titulo": "L", "detalle": "  "}),
        ("peritaciones", {}),
        ("peritaciones", {"tipo": "patología"}),
        ("peritaciones", {"fecha": None}),
        ("apuntes", {}),
        ("apuntes", {"tipo": "gasto", "concepto": "C", "importe": 1}),
        ("apuntes", {"fecha": "2026-02-01", "concepto": "C", "importe": 1}),
        ("apuntes", {"fecha": "2026-02-01", "tipo": "gasto", "importe": 1}),
        ("apuntes", {"fecha": "2026-02-01", "tipo": "  ", "concepto": "C", "importe": 1}),
        ("apuntes", {"fecha": "2026-02-01", "tipo": "gasto", "concepto": "  ", "importe": 1}),
        ("apuntes", {"fecha": "2026-02-01", "tipo": "gasto", "concepto": "C"}),
        ("apuntes", {"fecha": "2026-02-01", "tipo": "gasto", "concepto": "C", "importe": None}),
    ],
)
def test_campos_obligatorios(client, escenario_oficina, coleccion, item):
    respuesta = _crear(client, escenario_oficina.a_gestor_token, coleccion, item)
    assert respuesta.status_code == 422, f"{coleccion} {item} → {respuesta.status_code}"
    assert (
        _listar(client, escenario_oficina.a_gestor_token, coleccion).json()["items"] == []
    )


def test_importe_numerico_nunca_float_en_la_base(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    # Un valor numérico en texto se convierte, como hacía Number() en el cliente.
    creado = _crear(
        client,
        token,
        "apuntes",
        {
            "fecha": "2026-02-01",
            "tipo": "gasto",
            "concepto": "Material",
            "importe": "1234.50",
        },
    )
    assert creado.status_code == 200
    assert creado.json()["item"]["importe"] == 1234.5

    invalido = _crear(
        client,
        token,
        "apuntes",
        {
            "fecha": "2026-02-01",
            "tipo": "gasto",
            "concepto": "Material",
            "importe": "no-es-un-numero",
        },
    )
    assert invalido.status_code == 422

    booleano = _crear(
        client,
        token,
        "apuntes",
        {
            "fecha": "2026-02-01",
            "tipo": "gasto",
            "concepto": "Material",
            "importe": True,
        },
    )
    assert booleano.status_code == 422

    fecha_mala = _crear(
        client,
        token,
        "apuntes",
        {
            "fecha": "2026-13-40",
            "tipo": "gasto",
            "concepto": "Material",
            "importe": 1,
        },
    )
    assert fecha_mala.status_code == 422

    # En la base es NUMERIC (nunca float): el tipo de columna se fija aquí.
    with engine.connect() as connection:
        tipo = connection.execute(
            text(
                """
                SELECT data_type, numeric_precision, numeric_scale
                FROM information_schema.columns
                WHERE table_name = 'apuntes' AND column_name = 'importe'
                """
            )
        ).one()
    assert tipo == ("numeric", 14, 2)


# ---------------------------------------------------------------------------
# Compatibilidad del booleano antiguo «hecha»
# ---------------------------------------------------------------------------


def test_estado_y_hecha_se_sincronizan_al_escribir(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    # Solo título: estado pendiente y hecha false.
    solo_titulo = _crear(client, token, "tareas", {"titulo": "A"}).json()["item"]
    assert (solo_titulo["estado"], solo_titulo["hecha"]) == ("pendiente", False)

    # estado manda: hecha se deriva de él.
    con_estado = _crear(
        client, token, "tareas", {"titulo": "B", "estado": "hecha"}
    ).json()["item"]
    assert (con_estado["estado"], con_estado["hecha"]) == ("hecha", True)

    con_curso = _crear(
        client, token, "tareas", {"titulo": "C", "estado": "en_curso"}
    ).json()["item"]
    assert (con_curso["estado"], con_curso["hecha"]) == ("en_curso", False)

    # El booleano antiguo solo: estado se sincroniza para que la lectura cuadre.
    solo_hecha = _crear(
        client, token, "tareas", {"titulo": "D", "hecha": True}
    ).json()["item"]
    assert (solo_hecha["estado"], solo_hecha["hecha"]) == ("hecha", True)

    # Si llegan los dos y discrepan, manda estado (lectura del legacy:
    # ``t.estado || (t.hecha ? 'hecha' : 'pendiente')``).
    discrepancia = _crear(
        client,
        token,
        "tareas",
        {"titulo": "E", "estado": "en_curso", "hecha": True},
    ).json()["item"]
    assert (discrepancia["estado"], discrepancia["hecha"]) == ("en_curso", False)

    # En edición: avanzar de columna manda estado y hecha a la vez (kanban).
    avanzada = _actualizar(
        client,
        token,
        "tareas",
        con_curso["id"],
        {"estado": "hecha", "hecha": True},
    ).json()["item"]
    assert (avanzada["estado"], avanzada["hecha"]) == ("hecha", True)

    # Retroceder con el booleano antiguo solo: hecha false quita «hecha».
    retrocedida = _actualizar(
        client, token, "tareas", con_curso["id"], {"hecha": False}
    ).json()["item"]
    assert (retrocedida["estado"], retrocedida["hecha"]) == ("pendiente", False)

    # Solo hecha true sobre una tarea en curso: pasa a hecha.
    reavanzada = _actualizar(
        client, token, "tareas", con_curso["id"], {"hecha": True}
    ).json()["item"]
    assert (reavanzada["estado"], reavanzada["hecha"]) == ("hecha", True)

    # Los cambios se persisten en la lista.
    listado = {fila["id"]: fila for fila in _listar(client, token, "tareas").json()["items"]}
    assert listado[con_curso["id"]]["estado"] == "hecha"


def test_tareas_antiguas_con_hecha_y_sin_estado_se_leen_hechas(
    client, escenario_oficina
):
    """Los datos históricos tienen ``hecha:true`` sin ``estado``.

    La fila se inserta en crudo (como la dejaría la importación) y la API debe
    devolverla en la columna «hecha» sin tocar el dato almacenado.
    """
    token = escenario_oficina.a_gestor_token
    hecha_id = uuid.uuid4()
    pendiente_id = uuid.uuid4()
    with engine.begin() as connection:
        for identificador, titulo, hecha in (
            (hecha_id, "Antigua hecha", True),
            (pendiente_id, "Antigua pendiente", False),
        ):
            connection.execute(
                text(
                    """
                    INSERT INTO tareas (
                        id, asiento_id, titulo, estado, hecha, creado_en, actualizado_en
                    )
                    VALUES (
                        CAST(:id AS uuid), CAST(:asiento AS uuid), :titulo, NULL,
                        :hecha, now(), now()
                    )
                    """
                ),
                {
                    "id": str(identificador),
                    "asiento": str(ASIENTO_A),
                    "titulo": titulo,
                    "hecha": hecha,
                },
            )

    filas = {
        fila["id"]: fila for fila in _listar(client, token, "tareas").json()["items"]
    }
    assert filas[str(hecha_id)]["estado"] == "hecha"
    assert filas[str(hecha_id)]["hecha"] is True
    assert filas[str(pendiente_id)]["estado"] == "pendiente"
    assert filas[str(pendiente_id)]["hecha"] is False

    # El dato almacenado sigue intacto: la normalización es de lectura.
    with engine.connect() as connection:
        estado = connection.execute(
            text("SELECT estado FROM tareas WHERE id = CAST(:id AS uuid)"),
            {"id": str(hecha_id)},
        ).scalar_one()
    assert estado is None


# ---------------------------------------------------------------------------
# Acción «→ Tarea» de Lecciones
# ---------------------------------------------------------------------------


def _aplicar_tarea(client, token: str, leccion_id: str):
    return client.post(
        f"/api/oficina/lecciones/{leccion_id}/tarea", headers=auth(token)
    )


def test_leccion_a_tarea_crea_la_tarea_y_marca_aplicada(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    expediente = _expediente(client, token)
    leccion = _crear(
        client, token, "lecciones", _payload("lecciones", expediente)
    ).json()["item"]

    respuesta = _aplicar_tarea(client, token, leccion["id"])
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True

    tarea = cuerpo["tarea"]
    assert tarea["titulo"] == (
        "Aplicar lección: Verificar replanteo antes de cimentar"
    )
    assert tarea["estado"] == "pendiente"
    assert tarea["hecha"] is False
    assert tarea["expedienteId"] == expediente
    assert tarea["notas"] == "El replanteo se hizo tarde"
    assert tarea["vence"] is None

    assert cuerpo["leccion"]["id"] == leccion["id"]
    assert cuerpo["leccion"]["aplicada"] is True
    assert cuerpo["leccion"]["titulo"] == leccion["titulo"]

    # Ambas escrituras quedan persistidas.
    tareas = _listar(client, token, "tareas").json()["items"]
    assert [fila["id"] for fila in tareas] == [tarea["id"]]
    lecciones = _listar(client, token, "lecciones").json()["items"]
    assert lecciones[0]["aplicada"] is True


def test_leccion_a_tarea_recorta_el_titulo_a_sesenta(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    titulo = "T" * 80
    leccion = _crear(
        client,
        token,
        "lecciones",
        {"fecha": "2026-01-04", "titulo": titulo, "detalle": "d"},
    ).json()["item"]

    tarea = _aplicar_tarea(client, token, leccion["id"]).json()["tarea"]
    assert tarea["titulo"] == "Aplicar lección: " + "T" * 60
    assert tarea["expedienteId"] is None
    assert tarea["notas"] == "d"


def test_leccion_a_tarea_id_inexistente_o_ajeno(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    ajena = _crear(
        client,
        token_b,
        "lecciones",
        {"fecha": "2026-01-04", "titulo": "Solo de B", "detalle": "d"},
    ).json()["item"]

    respuesta = _aplicar_tarea(client, token_a, ajena["id"])
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}
    assert _listar(client, token_a, "tareas").json()["items"] == []

    malformado = _aplicar_tarea(client, token_a, "no-es-un-uuid")
    assert malformado.status_code == 404
    assert malformado.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

    # La lección de B sigue sin aplicar.
    assert _listar(client, token_b, "lecciones").json()["items"][0]["aplicada"] is False


# ---------------------------------------------------------------------------
# Validación cruzada de expedienteId
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("coleccion", ["tareas", "lecciones", "peritaciones", "apuntes"])
def test_expediente_debe_existir_en_el_asiento(client, escenario_oficina, coleccion):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    expediente_a = _expediente(client, token_a, "2026-A", "Propio")
    expediente_b = _expediente(client, token_b, "2026-B", "Ajeno")

    # Inexistente.
    respuesta = _crear(
        client, token_a, coleccion, _payload(coleccion, str(uuid.uuid4()))
    )
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "EXPEDIENTE_NO_EXISTE"}
    assert _listar(client, token_a, coleccion).json()["items"] == []

    # De otro asiento: misma respuesta, sin revelar que existe.
    respuesta = _crear(client, token_a, coleccion, _payload(coleccion, expediente_b))
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "EXPEDIENTE_NO_EXISTE"}

    # Propio: válido.
    creada = _crear(client, token_a, coleccion, _payload(coleccion, expediente_a))
    assert creada.status_code == 200
    item_id = creada.json()["item"]["id"]

    # La edición valida igual y no deja el registro a medias.
    respuesta = _actualizar(
        client, token_a, coleccion, item_id, {"expedienteId": expediente_b}
    )
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "EXPEDIENTE_NO_EXISTE"}
    guardado = _listar(client, token_a, coleccion).json()["items"][0]
    assert guardado["expedienteId"] == expediente_a

    # Un expedienteId malformado es un dato inválido (422), no un 404.
    malformado = _crear(
        client, token_a, coleccion, _payload(coleccion, "no-es-un-uuid")
    )
    assert malformado.status_code == 422


def test_expediente_id_vacio_es_nulo(client, escenario_oficina):
    """Un <select> sin expediente puede enviar cadena vacía, como en EX-04/05."""
    token = escenario_oficina.a_gestor_token
    respuesta = _crear(
        client,
        token,
        "tareas",
        {"titulo": "Sin expediente", "expedienteId": ""},
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["item"]["expedienteId"] is None


# ---------------------------------------------------------------------------
# Búsqueda global: huecos de EX-06
# ---------------------------------------------------------------------------


def _sembrar_busqueda_ex06(client, escenario) -> dict[str, str]:
    token_a = escenario.a_gestor_token
    token_b = escenario.b_gestor_token
    expediente = _expediente(client, token_a, "2026-778", "Expediente base")

    peritacion = _crear(
        client,
        token_a,
        "peritaciones",
        {
            "fecha": "2026-01-03",
            "cliente": "Vélez peritaje",
            "elemento": "Forjado sanitario",
            "expedienteId": expediente,
        },
    ).json()["item"]
    tarea = _crear(
        client,
        token_a,
        "tareas",
        {"titulo": "Vélez revisión", "estado": "en_curso"},
    ).json()["item"]
    leccion = _crear(
        client,
        token_a,
        "lecciones",
        {
            "fecha": "2026-01-04",
            "titulo": "Vélez lección",
            "detalle": "Detalle",
            "ambito": "gestión",
        },
    ).json()["item"]
    # Apuntes queda FUERA de la búsqueda, como en el legacy.
    apunte = _crear(
        client,
        token_a,
        "apuntes",
        {
            "fecha": "2026-02-01",
            "tipo": "gasto",
            "concepto": "Vélez apunte",
            "importe": 10,
        },
    ).json()["item"]

    # Ruido de otro asiento: no debe aparecer nunca.
    _crear(
        client,
        token_b,
        "peritaciones",
        {"fecha": "2026-01-03", "cliente": "Vélez secreto"},
    )
    _crear(client, token_b, "tareas", {"titulo": "Vélez secreto"})
    _crear(
        client,
        token_b,
        "lecciones",
        {"fecha": "2026-01-04", "titulo": "Vélez secreto", "detalle": "d"},
    )
    return {
        "peritaciones": peritacion["id"],
        "tareas": tarea["id"],
        "lecciones": leccion["id"],
        "apuntes": apunte["id"],
    }


def test_buscar_incluye_peritaciones_tareas_y_lecciones_en_orden(
    client, escenario_oficina
):
    ids = _sembrar_busqueda_ex06(client, escenario_oficina)
    headers = auth(escenario_oficina.a_gestor_token)

    respuesta = client.get("/api/buscar", params={"q": "velez"}, headers=headers)
    assert respuesta.status_code == 200
    resultados = respuesta.json()["resultados"]
    assert [r["vista"] for r in resultados] == [
        "Peritaciones",
        "Tareas",
        "Lecciones",
    ]
    assert [r["col"] for r in resultados] == ["peritaciones", "tareas", "lecciones"]
    assert [r["id"] for r in resultados] == [
        ids["peritaciones"],
        ids["tareas"],
        ids["lecciones"],
    ]
    assert all(
        set(r) == {"vista", "col", "id", "titulo", "detalle"} for r in resultados
    )
    assert "Vélez secreto" not in {r["titulo"] for r in resultados}

    # Peritaciones se busca por cliente (título) y elemento (detalle).
    assert resultados[0] == {
        "vista": "Peritaciones",
        "col": "peritaciones",
        "id": ids["peritaciones"],
        "titulo": "Vélez peritaje",
        "detalle": "Forjado sanitario",
    }
    # Tareas por titulo (título) y estado (detalle).
    assert resultados[1] == {
        "vista": "Tareas",
        "col": "tareas",
        "id": ids["tareas"],
        "titulo": "Vélez revisión",
        "detalle": "en_curso",
    }
    # Lecciones por titulo (título) y ambito (detalle).
    assert resultados[2] == {
        "vista": "Lecciones",
        "col": "lecciones",
        "id": ids["lecciones"],
        "titulo": "Vélez lección",
        "detalle": "gestión",
    }

    # Segundos campos de cada colección, plegando acentos.
    for consulta, esperado in (
        ("forjado", ids["peritaciones"]),
        ("en_curso", ids["tareas"]),
        ("gestion", ids["lecciones"]),
    ):
        respuesta = client.get(
            "/api/buscar", params={"q": consulta}, headers=headers
        )
        assert [r["id"] for r in respuesta.json()["resultados"]] == [esperado], consulta

    # Apuntes no participa en la búsqueda.
    cols = {
        r["col"]
        for r in client.get(
            "/api/buscar", params={"q": "apunte"}, headers=headers
        ).json()["resultados"]
    }
    assert "apuntes" not in cols


# ---------------------------------------------------------------------------
# Tope de 3 MB
# ---------------------------------------------------------------------------


def test_tope_de_tres_megas_por_item(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    grande = "x" * (3 * 1024 * 1024 + 1)

    respuesta = _crear(
        client, token, "tareas", {"titulo": "Enorme", "notas": grande}
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["ok"] is False
    assert respuesta.json()["error"] == "ITEM_DEMASIADO_GRANDE"
    assert _listar(client, token, "tareas").json()["items"] == []

    pequena = _crear(
        client, token, "tareas", {"titulo": "Pequeña", "notas": "x" * 1024}
    )
    assert pequena.status_code == 200
    item_id = pequena.json()["item"]["id"]

    respuesta = _actualizar(client, token, "tareas", item_id, {"notas": grande})
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "ITEM_DEMASIADO_GRANDE"
    assert _listar(client, token, "tareas").json()["items"][0]["notas"] == "x" * 1024
