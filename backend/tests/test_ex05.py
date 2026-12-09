"""Especificación ejecutable de EX-05 · Órdenes, Certificaciones, Actas y Licencias.

Derivación clean-room de la fuente anterior (no se copia código):

* Forma de respuesta de ``/api/oficina/<colección>``: lista ``{ok, items}``,
  alta y edición ``{ok, item}``, borrado ``{ok}``; id inexistente o malformado
  → 404 ``ITEM_NO_EXISTE``.
* Campos y obligatorios de los esquemas de formulario de la oficina:
  * orden: ``fecha``, ``expedienteId`` y ``descripcion``;
  * certificación: ``numero``, ``fecha`` y ``expedienteId``; ``importe`` es
    numérico y ``estado``/``concepto`` opcionales. ``fechaEmision`` y
    ``fechaCobro`` existen en los datos históricos (fixture de DSO) aunque no
    estén en el formulario, así que se conservan.
  * acta: ``fecha``, ``expedienteId`` y ``resumen``; ``tipo`` y
    ``participantes`` opcionales.
  * licencia: ``expedienteId`` y ``tramite``; ``organismo``,
    ``fechaSolicitud``, ``refExpediente``, ``estado`` y ``notas`` opcionales.
* El legacy **no** declara unicidad del número de certificación: dos
  certificaciones con el mismo número (incluso en el mismo expediente) son
  válidas. El detector de numeración repetida es un hecho, no una restricción.
* Validación cruzada: ``expedienteId`` debe existir en el asiento de la sesión
  en las cuatro colecciones. Un expediente de otro asiento y uno inexistente
  reciben la misma respuesta (404 ``EXPEDIENTE_NO_EXISTE``): no se revela lo
  ajeno.
* ``/api/buscar`` amplía el orden del legacy tras encargos con
  certificaciones → actas → órdenes → licencias. El hueco de peritaciones y
  tareas (EX-06) queda documentado en el servicio.
* Hechos deterministas: trámite con más de 60 días (solo ``presentada`` y
  ``subsanación``), antigüedad de cobros por tramos sobre ``emitida`` y DSO
  desde ``fechaEmision``/``fechaCobro``.
* Tope de 3 MB por ítem (413 ``ITEM_DEMASIADO_GRANDE``).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from ex05_soporte import ASIENTO_B, auth, confirmar

HOY = date.today()


def _hace(dias: int) -> str:
    return (HOY - timedelta(days=dias)).isoformat()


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


def _expediente(client, token: str, ref: str = "2026-500", titulo: str = "Base") -> str:
    respuesta = _crear(
        client, token, "expedientes", {"ref": ref, "titulo": titulo}
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]["id"]


def _payload(coleccion: str, expediente_id: str) -> dict:
    return {
        "ordenes": {
            "fecha": "2026-03-01",
            "expedienteId": expediente_id,
            "tipo": "replanteo",
            "descripcion": "Replanteo inicial",
        },
        "certificaciones": {
            "numero": "1",
            "fecha": "2026-04-01",
            "expedienteId": expediente_id,
            "importe": 3000.5,
            "estado": "emitida",
            "concepto": "Certificación mensual",
        },
        "actas": {
            "fecha": "2026-05-01",
            "expedienteId": expediente_id,
            "tipo": "replanteo",
            "participantes": "Dirección, contratista",
            "resumen": "Se acuerda el replanteo",
        },
        "licencias": {
            "expedienteId": expediente_id,
            "tramite": "obra menor",
            "organismo": "Ayuntamiento",
            "fechaSolicitud": "2026-06-01",
            "refExpediente": "LIC-7",
            "estado": "presentada",
            "notas": "Pendiente de informe",
        },
    }[coleccion]


# ---------------------------------------------------------------------------
# CRUD y forma de respuesta
# ---------------------------------------------------------------------------


def test_crud_ordenes_forma_legacy(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar(client, token, "ordenes")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(client, token, "ordenes", _payload("ordenes", expediente))
    assert creada.status_code == 200
    cuerpo = creada.json()
    assert cuerpo["ok"] is True
    item = cuerpo["item"]
    uuid.UUID(item["id"])
    assert item["fecha"] == "2026-03-01"
    assert item["expedienteId"] == expediente
    assert item["tipo"] == "replanteo"
    assert item["descripcion"] == "Replanteo inicial"
    assert _instante(item["creadoEn"]).tzinfo is not None
    assert _instante(item["actualizadoEn"]).tzinfo is not None
    assert "asiento_id" not in item and "asientoId" not in item

    listado = _listar(client, token, "ordenes")
    assert listado.status_code == 200
    assert listado.json()["ok"] is True
    assert [fila["id"] for fila in listado.json()["items"]] == [item["id"]]

    editada = _actualizar(
        client,
        token,
        "ordenes",
        item["id"],
        {
            "id": str(uuid.uuid4()),
            "creadoEn": "2000-01-01T00:00:00Z",
            "descripcion": "Replanteo corregido",
            "tipo": None,
        },
    )
    assert editada.status_code == 200
    actualizada = editada.json()["item"]
    assert actualizada["id"] == item["id"]
    assert actualizada["creadoEn"] == item["creadoEn"]
    assert actualizada["fecha"] == "2026-03-01"
    assert actualizada["descripcion"] == "Replanteo corregido"
    assert actualizada["tipo"] is None
    assert _instante(actualizada["actualizadoEn"]) >= _instante(item["actualizadoEn"])

    sin_gate = _borrar(client, token, "ordenes", item["id"], confirmado=False)
    assert sin_gate.status_code == 428
    assert sin_gate.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert len(_listar(client, token, "ordenes").json()["items"]) == 1

    borrada = _borrar(client, token, "ordenes", item["id"])
    assert borrada.status_code == 200
    assert borrada.json() == {"ok": True}
    assert _listar(client, token, "ordenes").json()["items"] == []

    fantasma = _borrar(client, token, "ordenes", item["id"])
    assert fantasma.status_code == 404
    assert fantasma.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

    malformada = _actualizar(
        client, token, "ordenes", "no-es-un-uuid", {"descripcion": "x"}
    )
    assert malformada.status_code == 404
    assert malformada.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}


def test_crud_certificaciones_forma_legacy(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar(client, token, "certificaciones")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(
        client, token, "certificaciones", _payload("certificaciones", expediente)
    )
    assert creada.status_code == 200
    item = creada.json()["item"]
    uuid.UUID(item["id"])
    assert item["numero"] == "1"
    assert item["fecha"] == "2026-04-01"
    assert item["expedienteId"] == expediente
    assert item["importe"] == 3000.5
    assert isinstance(item["importe"], float)
    assert item["estado"] == "emitida"
    assert item["concepto"] == "Certificación mensual"
    assert item["fechaEmision"] is None
    assert item["fechaCobro"] is None
    assert _instante(item["creadoEn"]).tzinfo is not None

    editada = _actualizar(
        client,
        token,
        "certificaciones",
        item["id"],
        {"estado": "cobrada", "fechaCobro": "2026-05-01"},
    )
    assert editada.status_code == 200
    actualizada = editada.json()["item"]
    assert actualizada["id"] == item["id"]
    assert actualizada["numero"] == "1"
    assert actualizada["estado"] == "cobrada"
    assert actualizada["fechaCobro"] == "2026-05-01"

    assert _borrar(client, token, "certificaciones", item["id"], False).status_code == 428
    assert _borrar(client, token, "certificaciones", item["id"]).status_code == 200
    assert _borrar(client, token, "certificaciones", item["id"]).status_code == 404


def test_crud_actas_forma_legacy(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar(client, token, "actas")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(client, token, "actas", _payload("actas", expediente))
    assert creada.status_code == 200
    item = creada.json()["item"]
    uuid.UUID(item["id"])
    assert item["fecha"] == "2026-05-01"
    assert item["expedienteId"] == expediente
    assert item["tipo"] == "replanteo"
    assert item["participantes"] == "Dirección, contratista"
    assert item["resumen"] == "Se acuerda el replanteo"
    assert _instante(item["creadoEn"]).tzinfo is not None

    editada = _actualizar(
        client, token, "actas", item["id"], {"resumen": "Resumen corregido"}
    )
    assert editada.status_code == 200
    assert editada.json()["item"]["resumen"] == "Resumen corregido"
    assert editada.json()["item"]["fecha"] == "2026-05-01"

    assert _borrar(client, token, "actas", item["id"], False).status_code == 428
    assert _borrar(client, token, "actas", item["id"]).status_code == 200
    assert _borrar(client, token, "actas", item["id"]).status_code == 404


def test_crud_licencias_forma_legacy(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar(client, token, "licencias")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(client, token, "licencias", _payload("licencias", expediente))
    assert creada.status_code == 200
    item = creada.json()["item"]
    uuid.UUID(item["id"])
    assert item["expedienteId"] == expediente
    assert item["tramite"] == "obra menor"
    assert item["organismo"] == "Ayuntamiento"
    assert item["fechaSolicitud"] == "2026-06-01"
    assert item["refExpediente"] == "LIC-7"
    assert item["estado"] == "presentada"
    assert item["notas"] == "Pendiente de informe"
    assert _instante(item["creadoEn"]).tzinfo is not None

    editada = _actualizar(
        client, token, "licencias", item["id"], {"estado": "concedida"}
    )
    assert editada.status_code == 200
    assert editada.json()["item"]["estado"] == "concedida"
    assert editada.json()["item"]["tramite"] == "obra menor"

    assert _borrar(client, token, "licencias", item["id"], False).status_code == 428
    assert _borrar(client, token, "licencias", item["id"]).status_code == 200
    assert _borrar(client, token, "licencias", item["id"]).status_code == 404


def test_altas_minimas_solo_con_obligatorios(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    orden = _crear(
        client,
        token,
        "ordenes",
        {"fecha": "2026-03-01", "expedienteId": expediente, "descripcion": "Mínima"},
    )
    assert orden.status_code == 200
    assert orden.json()["item"]["tipo"] is None

    certificacion = _crear(
        client,
        token,
        "certificaciones",
        {"numero": "1", "fecha": "2026-04-01", "expedienteId": expediente},
    )
    assert certificacion.status_code == 200
    datos = certificacion.json()["item"]
    assert datos["importe"] is None
    assert datos["estado"] is None
    assert datos["concepto"] is None
    assert datos["fechaEmision"] is None
    assert datos["fechaCobro"] is None

    acta = _crear(
        client,
        token,
        "actas",
        {"fecha": "2026-05-01", "expedienteId": expediente, "resumen": "Mínima"},
    )
    assert acta.status_code == 200
    assert acta.json()["item"]["tipo"] is None
    assert acta.json()["item"]["participantes"] is None

    licencia = _crear(
        client,
        token,
        "licencias",
        {"expedienteId": expediente, "tramite": "obra menor"},
    )
    assert licencia.status_code == 200
    datos = licencia.json()["item"]
    assert datos["organismo"] is None
    assert datos["fechaSolicitud"] is None
    assert datos["refExpediente"] is None
    assert datos["estado"] is None
    assert datos["notas"] is None


@pytest.mark.parametrize(
    ("coleccion", "item"),
    [
        ("ordenes", {"expedienteId": "PENDIENTE", "descripcion": "Sin fecha"}),
        ("ordenes", {"fecha": "2026-03-01", "descripcion": "Sin expediente"}),
        ("ordenes", {"fecha": "2026-03-01", "expedienteId": "PENDIENTE"}),
        (
            "ordenes",
            {"fecha": "2026-03-01", "expedienteId": "PENDIENTE", "descripcion": "   "},
        ),
        ("ordenes", {"fecha": None, "expedienteId": "PENDIENTE", "descripcion": "X"}),
        ("ordenes", {"fecha": "2026-03-01", "expedienteId": "", "descripcion": "X"}),
        ("certificaciones", {"fecha": "2026-04-01", "expedienteId": "PENDIENTE"}),
        ("certificaciones", {"numero": "1", "expedienteId": "PENDIENTE"}),
        ("certificaciones", {"numero": "1", "fecha": "2026-04-01"}),
        (
            "certificaciones",
            {"numero": "  ", "fecha": "2026-04-01", "expedienteId": "PENDIENTE"},
        ),
        ("actas", {"expedienteId": "PENDIENTE", "resumen": "Sin fecha"}),
        ("actas", {"fecha": "2026-05-01", "resumen": "Sin expediente"}),
        ("actas", {"fecha": "2026-05-01", "expedienteId": "PENDIENTE"}),
        (
            "actas",
            {"fecha": "2026-05-01", "expedienteId": "PENDIENTE", "resumen": "  "},
        ),
        ("licencias", {"tramite": "obra menor"}),
        ("licencias", {"expedienteId": "PENDIENTE"}),
        ("licencias", {"expedienteId": "PENDIENTE", "tramite": "   "}),
    ],
)
def test_campos_obligatorios(client, escenario_ex05, coleccion, item):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)
    if item.get("expedienteId") == "PENDIENTE":
        item = {**item, "expedienteId": expediente}

    respuesta = _crear(client, token, coleccion, item)
    assert respuesta.status_code == 422, f"{coleccion} {item} → {respuesta.status_code}"
    assert _listar(client, token, coleccion).json()["items"] == []


def test_certificacion_importe_numerico_y_fechas_de_cobro(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    # El formulario legacy usa input number; un valor numérico en texto se
    # convierte, como hacía Number() en el cliente.
    creada = _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "7",
            "fecha": "2026-04-01",
            "expedienteId": expediente,
            "importe": "1234.50",
            "fechaEmision": "2026-04-01",
            "fechaCobro": "2026-05-01",
        },
    )
    assert creada.status_code == 200
    datos = creada.json()["item"]
    assert datos["importe"] == 1234.5
    assert datos["fechaEmision"] == "2026-04-01"
    assert datos["fechaCobro"] == "2026-05-01"

    invalido = _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "8",
            "fecha": "2026-04-01",
            "expedienteId": expediente,
            "importe": "no-es-un-numero",
        },
    )
    assert invalido.status_code == 422

    fecha_mala = _crear(
        client,
        token,
        "certificaciones",
        {"numero": "9", "fecha": "2026-13-40", "expedienteId": expediente},
    )
    assert fecha_mala.status_code == 422


def test_no_hay_unicidad_de_numero_de_certificacion(client, escenario_ex05):
    """El legacy permitía el mismo número, incluso en el mismo expediente.

    La detección de numeración repetida es un hecho (ver hechos), nunca una
    restricción de base ni un 409 en el alta.
    """
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)
    base = {
        "numero": "1",
        "fecha": "2026-04-01",
        "expedienteId": expediente,
        "importe": 100,
        "estado": "emitida",
    }

    una = _crear(client, token, "certificaciones", base)
    otra = _crear(client, token, "certificaciones", {**base, "importe": 200})
    assert una.status_code == otra.status_code == 200
    assert len(_listar(client, token, "certificaciones").json()["items"]) == 2


# ---------------------------------------------------------------------------
# Validación cruzada de expedienteId
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("coleccion", ["ordenes", "certificaciones", "actas", "licencias"])
def test_expediente_debe_existir_en_el_asiento(client, escenario_ex05, coleccion):
    token_a = escenario_ex05.a_gestor_token
    token_b = escenario_ex05.b_gestor_token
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
    respuesta = _crear(
        client, token_a, coleccion, _payload(coleccion, expediente_b)
    )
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


# ---------------------------------------------------------------------------
# Búsqueda global ampliada
# ---------------------------------------------------------------------------


def _sembrar_busqueda_ex05(client, escenario) -> dict[str, str]:
    token = escenario.a_gestor_token
    expediente = _expediente(client, token, "2026-777", "Expediente base")
    certificacion = _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "CERT-Vélez",
            "fecha": "2026-04-01",
            "expedienteId": expediente,
            "estado": "emitida",
        },
    ).json()["item"]
    acta = _crear(
        client,
        token,
        "actas",
        {
            "fecha": "2026-05-01",
            "expedienteId": expediente,
            "tipo": "Vélez",
            "resumen": "Reunión de obra",
        },
    ).json()["item"]
    orden = _crear(
        client,
        token,
        "ordenes",
        {
            "fecha": "2026-03-01",
            "expedienteId": expediente,
            "tipo": "Vélez",
            "descripcion": "Visita de obra",
        },
    ).json()["item"]
    licencia = _crear(
        client,
        token,
        "licencias",
        {
            "expedienteId": expediente,
            "tramite": "Vélez",
            "organismo": "Ayuntamiento",
        },
    ).json()["item"]

    # Ruido de otro asiento: no debe aparecer nunca.
    expediente_b = _expediente(client, escenario.b_gestor_token, "2026-B", "B")
    _crear(
        client,
        escenario.b_gestor_token,
        "licencias",
        {
            "expedienteId": expediente_b,
            "tramite": "Vélez secreto",
            "organismo": "Otro",
        },
    )
    return {
        "expediente": expediente,
        "certificaciones": certificacion["id"],
        "actas": acta["id"],
        "ordenes": orden["id"],
        "licencias": licencia["id"],
    }


def test_buscar_incluye_las_cuatro_colecciones_en_orden(client, escenario_ex05):
    ids = _sembrar_busqueda_ex05(client, escenario_ex05)
    headers = auth(escenario_ex05.a_gestor_token)

    respuesta = client.get("/api/buscar", params={"q": "velez"}, headers=headers)
    assert respuesta.status_code == 200
    resultados = respuesta.json()["resultados"]
    assert [r["vista"] for r in resultados] == [
        "Certificaciones",
        "Actas",
        "Ordenes",
        "Licencias",
    ]
    assert [r["col"] for r in resultados] == [
        "certificaciones",
        "actas",
        "ordenes",
        "licencias",
    ]
    assert [r["id"] for r in resultados] == [
        ids["certificaciones"],
        ids["actas"],
        ids["ordenes"],
        ids["licencias"],
    ]
    assert all(
        set(r) == {"vista", "col", "id", "titulo", "detalle"} for r in resultados
    )
    assert "Vélez secreto" not in {r["titulo"] for r in resultados}

    assert resultados[0] == {
        "vista": "Certificaciones",
        "col": "certificaciones",
        "id": ids["certificaciones"],
        "titulo": "CERT-Vélez",
        "detalle": "emitida",
    }
    assert resultados[1] == {
        "vista": "Actas",
        "col": "actas",
        "id": ids["actas"],
        "titulo": "Vélez",
        "detalle": "Reunión de obra",
    }
    assert resultados[2] == {
        "vista": "Ordenes",
        "col": "ordenes",
        "id": ids["ordenes"],
        "titulo": "Vélez",
        "detalle": "Visita de obra",
    }
    assert resultados[3] == {
        "vista": "Licencias",
        "col": "licencias",
        "id": ids["licencias"],
        "titulo": "Vélez",
        "detalle": "Ayuntamiento",
    }

    # Segundos campos de cada colección, plegando acentos.
    assert [
        r["id"]
        for r in client.get(
            "/api/buscar", params={"q": "emitida"}, headers=headers
        ).json()["resultados"]
    ] == [ids["certificaciones"]]
    assert [
        r["id"]
        for r in client.get(
            "/api/buscar", params={"q": "reunion"}, headers=headers
        ).json()["resultados"]
    ] == [ids["actas"]]
    assert [
        r["id"]
        for r in client.get(
            "/api/buscar", params={"q": "visita"}, headers=headers
        ).json()["resultados"]
    ] == [ids["ordenes"]]
    assert [
        r["id"]
        for r in client.get(
            "/api/buscar", params={"q": "ayuntamiento"}, headers=headers
        ).json()["resultados"]
    ] == [ids["licencias"]]

    # El parámetro asiento no filtra: manda la sesión.
    respuesta = client.get(
        "/api/buscar",
        params={"q": "velez", "asiento": str(ASIENTO_B)},
        headers=headers,
    )
    assert [r["id"] for r in respuesta.json()["resultados"]] == [
        ids["certificaciones"],
        ids["actas"],
        ids["ordenes"],
        ids["licencias"],
    ]


# ---------------------------------------------------------------------------
# Tope de 3 MB
# ---------------------------------------------------------------------------


def test_tope_de_tres_megas_por_item(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)
    grande = "x" * (3 * 1024 * 1024 + 1)

    respuesta = _crear(
        client,
        token,
        "licencias",
        {"expedienteId": expediente, "tramite": "obra menor", "notas": grande},
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["ok"] is False
    assert respuesta.json()["error"] == "ITEM_DEMASIADO_GRANDE"
    assert _listar(client, token, "licencias").json()["items"] == []

    pequena = _crear(
        client,
        token,
        "licencias",
        {
            "expedienteId": expediente,
            "tramite": "obra menor",
            "notas": "x" * 1024,
        },
    )
    assert pequena.status_code == 200
    item_id = pequena.json()["item"]["id"]

    respuesta = _actualizar(
        client, token, "licencias", item_id, {"notas": grande}
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "ITEM_DEMASIADO_GRANDE"
    assert _listar(client, token, "licencias").json()["items"][0]["notas"] == "x" * 1024


# ---------------------------------------------------------------------------
# Hechos deterministas servidos por el servidor
# ---------------------------------------------------------------------------


def _hechos(client, token: str):
    respuesta = client.get("/api/oficina/hechos", headers=auth(token))
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    return cuerpo


def test_hechos_licencias_mas_de_sesenta_dias(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    def crear(tramite: str, dias: int | None, estado: str) -> str:
        item = {"expedienteId": expediente, "tramite": tramite, "estado": estado}
        if dias is not None:
            item["fechaSolicitud"] = _hace(dias)
        respuesta = _crear(client, token, "licencias", item)
        assert respuesta.status_code == 200, respuesta.text
        return respuesta.json()["item"]["id"]

    sesenta = crear("sesenta", 60, "presentada")
    sesenta_y_uno = crear("sesenta y uno", 61, "presentada")
    subsanacion = crear("subsanacion", 61, "subsanación")
    concedida = crear("concedida", 100, "concedida")
    denegada = crear("denegada", 100, "denegada")
    pendiente = crear("pendiente", 100, "pendiente de presentar")
    sin_fecha = crear("sin fecha", None, "presentada")

    hechos = _hechos(client, token)["licencias"]
    assert hechos["resumen"] == {
        "total": 7,
        "enCurso": 4,
        "subsanacion": 1,
        "atascadas": 2,
    }
    assert {fila["id"] for fila in hechos["atascadas"]} == {
        sesenta_y_uno,
        subsanacion,
    }
    por_id = {fila["id"]: fila for fila in hechos["tramites"]}
    assert por_id[sesenta]["diasDesdeSolicitud"] == 60
    assert por_id[sesenta]["atascada"] is False
    assert por_id[sesenta_y_uno]["diasDesdeSolicitud"] == 61
    assert por_id[sesenta_y_uno]["atascada"] is True
    assert por_id[subsanacion]["atascada"] is True
    for ajeno in (concedida, denegada, pendiente):
        assert por_id[ajeno]["atascada"] is False
    assert por_id[sin_fecha]["diasDesdeSolicitud"] is None
    assert por_id[sin_fecha]["atascada"] is False


def test_hechos_certificaciones_tramos_de_antiguedad(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    def crear(numero: str, dias: int, importe: float, estado="emitida") -> str:
        respuesta = _crear(
            client,
            token,
            "certificaciones",
            {
                "numero": numero,
                "fecha": _hace(dias),
                "expedienteId": expediente,
                "importe": importe,
                "estado": estado,
            },
        )
        assert respuesta.status_code == 200, respuesta.text
        return respuesta.json()["item"]["id"]

    crear("0", 0, 10)
    crear("30", 30, 20)
    crear("31", 31, 30)
    crear("60", 60, 40)
    crear("61", 61, 50)
    crear("90", 90, 60)
    crear("91", 91, 70)
    crear("cobrada", 200, 999, "cobrada")
    crear("borrador", 200, 999, "borrador")

    hechos = _hechos(client, token)["certificaciones"]
    assert hechos["antiguedad"] == {
        "0-30": 30,
        "31-60": 70,
        "61-90": 110,
        ">90": 70,
    }
    por_tramo = {fila["tramo"] for fila in hechos["pendientes"]}
    assert por_tramo == {"0-30", "31-60", "61-90", ">90"}
    assert all(fila["diasEmitida"] is not None for fila in hechos["pendientes"])


def test_hechos_dso_fixture_sellado(client, escenario_ex05):
    """Fixture de DSO del legacy: cobradas a 30, 15 y 10 días → 18."""
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)

    for numero, dias in (("1", 30), ("2", 15), ("3", 10)):
        respuesta = _crear(
            client,
            token,
            "certificaciones",
            {
                "numero": numero,
                "fecha": _hace(dias),
                "expedienteId": expediente,
                "importe": 1000,
                "estado": "cobrada",
                "fechaEmision": _hace(dias),
                "fechaCobro": HOY.isoformat(),
            },
        )
        assert respuesta.status_code == 200, respuesta.text

    # Una cobrada sin fechaCobro y una emitida no entran en el DSO.
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "sin-cobro",
            "fecha": _hace(50),
            "expedienteId": expediente,
            "importe": 500,
            "estado": "cobrada",
        },
    )
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "emitida",
            "fecha": _hace(10),
            "expedienteId": expediente,
            "importe": 500,
            "estado": "emitida",
        },
    )

    hechos = _hechos(client, token)["certificaciones"]
    assert hechos["dso"] == 18
    assert hechos["dsoCobradas"] == 3


def test_hechos_numeracion_duplicada(client, escenario_ex05):
    token = escenario_ex05.a_gestor_token
    expediente = _expediente(client, token)
    otro = _expediente(client, token, "2026-501", "Otro")

    for expediente_id, importe in ((expediente, 100), (expediente, 200)):
        _crear(
            client,
            token,
            "certificaciones",
            {
                "numero": "1",
                "fecha": "2026-04-01",
                "expedienteId": expediente_id,
                "importe": importe,
                "estado": "emitida",
            },
        )
    # Mismo número en otro expediente: el legacy no lo considera duplicado.
    _crear(
        client,
        token,
        "certificaciones",
        {
            "numero": "1",
            "fecha": "2026-04-01",
            "expedienteId": otro,
            "importe": 300,
            "estado": "emitida",
        },
    )

    duplicadas = _hechos(client, token)["certificaciones"]["numeracionDuplicada"]
    assert len(duplicadas) == 1
    assert duplicadas[0]["numero"] == "1"
    assert duplicadas[0]["expedienteId"] == expediente
