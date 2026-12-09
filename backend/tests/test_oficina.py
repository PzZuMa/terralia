"""Especificación ejecutable de EX-04 · Clientes, Encargos y Expedientes.

Derivación clean-room de la fuente anterior (no se copia código):

* Forma de respuesta de ``/api/oficina/<colección>``: lista ``{ok, items}``,
  alta y edición ``{ok, item}``, borrado ``{ok}``; id inexistente o malformado
  → 404 ``ITEM_NO_EXISTE``.
* Campos y obligatorios de los esquemas de formulario de la vista de oficina:
  cliente con ``nombre`` obligatorio; expediente con ``ref`` y ``titulo``;
  encargo con ``titulo``. Los importes son numéricos y ``probabilidad`` es
  entera entre 0 y 100.
* El legacy **no** declara unicidad de nombre ni de referencia: dos clientes
  con el mismo nombre en distinto caso y dos expedientes con la misma ref son
  válidos. Se fija aquí para que nadie añada un UNIQUE por iniciativa propia.
* Validación cruzada: ``expedientes.clienteId`` debe existir en el asiento de
  la sesión. Un cliente de otro asiento y uno inexistente reciben la misma
  respuesta (404 ``CLIENTE_NO_EXISTE``): no se revela lo ajeno.
* ``/api/buscar``: q mínimo 2 tras plegar acentos, insensible a mayúsculas y
  acentos, 30 resultados como máximo, solo el asiento de la sesión y la forma
  ``{vista, col, id, titulo, detalle}`` con los campos por colección del legacy.
* Tope de 3 MB por ítem (413 ``ITEM_DEMASIADO_GRANDE``).
* ``/api/tags`` no existe como ruta local en el legacy: las únicas apariciones
  son llamadas salientes a la API de Paperless dentro de UrbaLex/evidencias.
  No se inventa; el asunto queda en EX-19.
"""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from oficina_soporte import ASIENTO_B, auth

CLIENTE = {
    "nombre": "Comunidad Mar 3",
    "nif": "B-12345678",
    "contacto": "Ana Pérez",
    "telefono": "600 111 222",
    "email": "c@x.es",
    "direccion": "C/ Mar 3, 12",
    "notas": "Cliente histórico",
}

EXPEDIENTE = {
    "ref": "2026-014",
    "titulo": "Reforma vivienda Mare de Déu 12",
    "direccion": "C/ Mare de Déu 12",
    "municipio": "Vélez-Málaga",
    "tipo": "reforma",
    "estado": "en obra",
    "honorarios": 20000,
    "notas": "Pactados por fases",
}

ENCARGO = {
    "titulo": "Concurso escuela",
    "cliente": "Ayuntamiento de Vélez",
    "tipo": "concurso",
    "importe": 10000.5,
    "probabilidad": 30,
    "fecha": "2026-01-15",
    "estado": "lead",
    "notas": "Entrega de propuesta en febrero",
}


def _crear(client, token: str, coleccion: str, item: dict):
    return client.post(
        f"/api/oficina/{coleccion}",
        json={"item": item},
        headers=auth(token),
    )


def _listar(client, token: str, coleccion: str):
    return client.get(f"/api/oficina/{coleccion}", headers=auth(token))


def _actualizar(client, token: str, coleccion: str, item_id: str, item: dict):
    return client.put(
        f"/api/oficina/{coleccion}/{item_id}",
        json={"item": item},
        headers=auth(token),
    )


def _borrar(client, token: str, coleccion: str, item_id: str, confirmado: bool = True):
    headers = auth(token)
    if confirmado:
        headers["X-Confirmar"] = "SI"
    return client.delete(f"/api/oficina/{coleccion}/{item_id}", headers=headers)


def _instante(valor: str) -> datetime:
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


# ---------------------------------------------------------------------------
# CRUD y forma de respuesta
# ---------------------------------------------------------------------------


def test_crud_clientes_forma_legacy(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    vacia = _listar(client, token, "clientes")
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _crear(client, token, "clientes", CLIENTE)
    assert creada.status_code == 200
    cuerpo = creada.json()
    assert cuerpo["ok"] is True
    item = cuerpo["item"]
    uuid.UUID(item["id"])
    assert item["nombre"] == CLIENTE["nombre"]
    assert item["nif"] == CLIENTE["nif"]
    assert item["contacto"] == CLIENTE["contacto"]
    assert item["telefono"] == CLIENTE["telefono"]
    assert item["email"] == CLIENTE["email"]
    assert item["direccion"] == CLIENTE["direccion"]
    assert item["notas"] == CLIENTE["notas"]
    assert _instante(item["creadoEn"]).tzinfo is not None
    assert _instante(item["actualizadoEn"]).tzinfo is not None
    assert "asiento_id" not in item and "asientoId" not in item

    listado = _listar(client, token, "clientes")
    assert listado.status_code == 200
    assert listado.json()["ok"] is True
    assert [fila["id"] for fila in listado.json()["items"]] == [item["id"]]

    # PUT fusiona: los campos no enviados se conservan y los metadatos no se
    # pueden sobrescribir desde el cliente (id/creadoEn se preservan).
    otro_id = str(uuid.uuid4())
    editada = _actualizar(
        client,
        token,
        "clientes",
        item["id"],
        {
            "id": otro_id,
            "creadoEn": "2000-01-01T00:00:00Z",
            "telefono": "611 333 444",
            "notas": None,
        },
    )
    assert editada.status_code == 200
    actualizada = editada.json()["item"]
    assert actualizada["id"] == item["id"]
    assert actualizada["creadoEn"] == item["creadoEn"]
    assert actualizada["telefono"] == "611 333 444"
    assert actualizada["nombre"] == CLIENTE["nombre"]
    assert actualizada["notas"] is None
    assert _instante(actualizada["actualizadoEn"]) >= _instante(item["actualizadoEn"])

    # Sin confirmación humana no se borra.
    sin_gate = _borrar(client, token, "clientes", item["id"], confirmado=False)
    assert sin_gate.status_code == 428
    assert sin_gate.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert len(_listar(client, token, "clientes").json()["items"]) == 1

    borrada = _borrar(client, token, "clientes", item["id"])
    assert borrada.status_code == 200
    assert borrada.json() == {"ok": True}
    assert _listar(client, token, "clientes").json()["items"] == []

    fantasma = _borrar(client, token, "clientes", item["id"])
    assert fantasma.status_code == 404
    assert fantasma.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

    malformada = _actualizar(client, token, "clientes", "no-es-un-uuid", {"telefono": "x"})
    assert malformada.status_code == 404
    assert malformada.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}


def test_crud_expedientes_y_encargos_forma_legacy(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    cliente = _crear(
        client, token, "clientes", {"nombre": "Promotora Sur", "email": "no-es-un-email"}
    )
    assert cliente.status_code == 200, "el legacy no valida formato de email"

    expediente = _crear(
        client,
        token,
        "expedientes",
        {**EXPEDIENTE, "clienteId": cliente.json()["item"]["id"]},
    )
    assert expediente.status_code == 200
    datos = expediente.json()["item"]
    assert datos["ref"] == EXPEDIENTE["ref"]
    assert datos["titulo"] == EXPEDIENTE["titulo"]
    assert datos["clienteId"] == cliente.json()["item"]["id"]
    assert datos["direccion"] == EXPEDIENTE["direccion"]
    assert datos["municipio"] == EXPEDIENTE["municipio"]
    assert datos["tipo"] == EXPEDIENTE["tipo"]
    assert datos["estado"] == EXPEDIENTE["estado"]
    assert datos["honorarios"] == 20000.0
    assert isinstance(datos["honorarios"], float)
    assert datos["notas"] == EXPEDIENTE["notas"]

    editado = _actualizar(
        client, token, "expedientes", datos["id"], {"estado": "terminado"}
    )
    assert editado.status_code == 200
    assert editado.json()["item"]["estado"] == "terminado"
    assert editado.json()["item"]["ref"] == EXPEDIENTE["ref"]

    encargo = _crear(client, token, "encargos", ENCARGO)
    assert encargo.status_code == 200
    datos_encargo = encargo.json()["item"]
    assert datos_encargo["titulo"] == ENCARGO["titulo"]
    assert datos_encargo["cliente"] == ENCARGO["cliente"]
    assert datos_encargo["tipo"] == ENCARGO["tipo"]
    assert datos_encargo["importe"] == 10000.5
    assert datos_encargo["probabilidad"] == 30
    assert datos_encargo["fecha"] == "2026-01-15"
    assert datos_encargo["estado"] == "lead"
    assert datos_encargo["notas"] == ENCARGO["notas"]

    # Borrado con gate humano y 404 estable en las tres colecciones.
    for coleccion, item_id in (
        ("expedientes", datos["id"]),
        ("encargos", datos_encargo["id"]),
    ):
        assert _borrar(client, token, coleccion, item_id, confirmado=False).status_code == 428
        respuesta = _borrar(client, token, coleccion, item_id)
        assert respuesta.status_code == 200
        assert respuesta.json() == {"ok": True}
        assert _borrar(client, token, coleccion, item_id).status_code == 404
        assert _listar(client, token, coleccion).json()["items"] == []


@pytest.mark.parametrize(
    ("coleccion", "item"),
    [
        ("clientes", {}),
        ("clientes", {"nombre": ""}),
        ("clientes", {"nombre": "   "}),
        ("expedientes", {"titulo": "Sin referencia"}),
        ("expedientes", {"ref": "2026-001"}),
        ("expedientes", {"ref": "", "titulo": "Vacía"}),
        ("encargos", {}),
        ("encargos", {"titulo": "  "}),
    ],
)
def test_campos_obligatorios(client, escenario_oficina, coleccion, item):
    respuesta = _crear(client, escenario_oficina.a_gestor_token, coleccion, item)
    assert respuesta.status_code == 422, f"{coleccion} {item} → {respuesta.status_code}"
    assert _listar(client, escenario_oficina.a_gestor_token, coleccion).json()["items"] == []


@pytest.mark.parametrize("probabilidad", [-1, 101, 20.5, "treinta"])
def test_probabilidad_entera_entre_cero_y_cien(client, escenario_oficina, probabilidad):
    respuesta = _crear(
        client,
        escenario_oficina.a_gestor_token,
        "encargos",
        {**ENCARGO, "probabilidad": probabilidad},
    )
    assert respuesta.status_code == 422, (
        f"probabilidad {probabilidad!r} → {respuesta.status_code}"
    )


@pytest.mark.parametrize("probabilidad", [0, 100])
def test_probabilidad_en_los_limites(client, escenario_oficina, probabilidad):
    respuesta = _crear(
        client,
        escenario_oficina.a_gestor_token,
        "encargos",
        {**ENCARGO, "probabilidad": probabilidad},
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["item"]["probabilidad"] == probabilidad


def test_no_hay_unicidad_de_nombre_ni_de_ref(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token

    uno = _crear(client, token, "clientes", {"nombre": "Comunidad Mar 3"})
    dos = _crear(client, token, "clientes", {"nombre": "comunidad mar 3"})
    assert uno.status_code == dos.status_code == 200
    assert len(_listar(client, token, "clientes").json()["items"]) == 2

    uno = _crear(client, token, "expedientes", {"ref": "2026-001", "titulo": "A"})
    dos = _crear(client, token, "expedientes", {"ref": "2026-001", "titulo": "B"})
    assert uno.status_code == dos.status_code == 200
    assert len(_listar(client, token, "expedientes").json()["items"]) == 2


# ---------------------------------------------------------------------------
# Validación cruzada de referencias
# ---------------------------------------------------------------------------


def test_expediente_exige_cliente_del_mismo_asiento_sin_revelar(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token

    # Cliente inexistente en el asiento A.
    inexistente = str(uuid.uuid4())
    respuesta = _crear(
        client,
        token_a,
        "expedientes",
        {"ref": "2026-100", "titulo": "Sin cliente", "clienteId": inexistente},
    )
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "CLIENTE_NO_EXISTE"}
    assert _listar(client, token_a, "expedientes").json()["items"] == []

    # Cliente real, pero de otro asiento: misma respuesta, sin revelar nada.
    ajeno = _crear(client, token_b, "clientes", {"nombre": "Cliente B"})
    assert ajeno.status_code == 200
    ajena_id = ajeno.json()["item"]["id"]

    respuesta = _crear(
        client,
        token_a,
        "expedientes",
        {"ref": "2026-101", "titulo": "Cliente ajeno", "clienteId": ajena_id},
    )
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "CLIENTE_NO_EXISTE"}

    # El cliente propio sí vale.
    propio = _crear(client, token_a, "clientes", {"nombre": "Cliente A"})
    propio_id = propio.json()["item"]["id"]
    creado = _crear(
        client,
        token_a,
        "expedientes",
        {"ref": "2026-102", "titulo": "Cliente propio", "clienteId": propio_id},
    )
    assert creado.status_code == 200
    expediente_id = creado.json()["item"]["id"]

    # La edición valida igual y no deja el expediente a medias.
    respuesta = _actualizar(
        client,
        token_a,
        "expedientes",
        expediente_id,
        {"clienteId": ajena_id},
    )
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "CLIENTE_NO_EXISTE"}
    guardado = _listar(client, token_a, "expedientes").json()["items"][0]
    assert guardado["clienteId"] == propio_id

    # Sin cliente asignado el expediente es válido (la referencia es opcional).
    sin_cliente = _crear(
        client, token_a, "expedientes", {"ref": "2026-103", "titulo": "Sin cliente aún"}
    )
    assert sin_cliente.status_code == 200
    assert sin_cliente.json()["item"]["clienteId"] is None

    # Un clienteId malformado es un dato inválido (422), no un 404.
    malformado = _crear(
        client,
        token_a,
        "expedientes",
        {"ref": "2026-104", "titulo": "Malformado", "clienteId": "c1"},
    )
    assert malformado.status_code == 422

    # En encargos, ``cliente`` es texto libre en el legacy: no se valida.
    libre = _crear(
        client,
        token_a,
        "encargos",
        {"titulo": "Contacto directo", "cliente": "Cualquiera, S.L."},
    )
    assert libre.status_code == 200
    assert libre.json()["item"]["cliente"] == "Cualquiera, S.L."


# ---------------------------------------------------------------------------
# Búsqueda global
# ---------------------------------------------------------------------------


def _sembrar_busqueda(client, escenario) -> dict[str, str]:
    token_a = escenario.a_gestor_token
    token_b = escenario.b_gestor_token

    cliente = _crear(
        client,
        token_a,
        "clientes",
        {
            "nombre": "Comunidad Vélez",
            "nif": "B-12345678",
            "email": "vecinos@velez.es",
            "telefono": "600",
        },
    ).json()["item"]
    _crear(client, token_a, "clientes", {"nombre": "Obras del Sur", "nif": "B-999"})
    expediente = _crear(
        client,
        token_a,
        "expedientes",
        {
            "ref": "2026-014",
            "titulo": "Reforma vivienda",
            "clienteId": cliente["id"],
            "municipio": "Vélez-Málaga",
            "estado": "en obra",
        },
    ).json()["item"]
    encargo = _crear(
        client,
        token_a,
        "encargos",
        {"titulo": "Concurso escuela", "cliente": "Ayuntamiento de Vélez"},
    ).json()["item"]
    _crear(client, token_b, "clientes", {"nombre": "Vélez secreto", "nif": "B-SECRETO"})
    return {
        "cliente": cliente["id"],
        "expediente": expediente["id"],
        "encargo": encargo["id"],
    }


def test_buscar_pliega_acentos_y_limita_al_asiento(client, escenario_oficina):
    ids = _sembrar_busqueda(client, escenario_oficina)
    headers = auth(escenario_oficina.a_gestor_token)

    for consulta in ("Vélez", "velez", "VELEZ", "  vélez  "):
        respuesta = client.get("/api/buscar", params={"q": consulta}, headers=headers)
        assert respuesta.status_code == 200, consulta
        resultados = respuesta.json()["resultados"]
        assert [r["vista"] for r in resultados] == [
            "Clientes",
            "Expedientes",
            "Encargos",
        ], consulta
        assert [r["col"] for r in resultados] == ["clientes", "expedientes", "encargos"]
        assert [r["id"] for r in resultados] == [
            ids["cliente"],
            ids["expediente"],
            ids["encargo"],
        ]
        assert all(set(r) == {"vista", "col", "id", "titulo", "detalle"} for r in resultados)
        assert "Vélez secreto" not in {r["titulo"] for r in resultados}

    clientes, expedientes, encargos = [
        r
        for r in client.get(
            "/api/buscar", params={"q": "velez"}, headers=headers
        ).json()["resultados"]
    ]
    assert clientes == {
        "vista": "Clientes",
        "col": "clientes",
        "id": ids["cliente"],
        "titulo": "Comunidad Vélez",
        "detalle": "B-12345678 · vecinos@velez.es",
    }
    assert expedientes == {
        "vista": "Expedientes",
        "col": "expedientes",
        "id": ids["expediente"],
        "titulo": "2026-014",
        "detalle": "Reforma vivienda · Vélez-Málaga · en obra",
    }
    assert encargos == {
        "vista": "Encargos",
        "col": "encargos",
        "id": ids["encargo"],
        "titulo": "Concurso escuela",
        "detalle": "Ayuntamiento de Vélez",
    }

    # Campos por colección: nif, email, municipio y cliente.
    assert [
        r["id"]
        for r in client.get(
            "/api/buscar", params={"q": "B-1234"}, headers=headers
        ).json()["resultados"]
    ] == [ids["cliente"]]
    assert [
        r["id"]
        for r in client.get(
            "/api/buscar", params={"q": "vecinos@"}, headers=headers
        ).json()["resultados"]
    ] == [ids["cliente"]]
    assert [
        r["id"]
        for r in client.get(
            "/api/buscar", params={"q": "malaga"}, headers=headers
        ).json()["resultados"]
    ] == [ids["expediente"]]
    assert [
        r["id"]
        for r in client.get(
            "/api/buscar", params={"q": "ayuntamiento"}, headers=headers
        ).json()["resultados"]
    ] == [ids["encargo"]]

    # El parámetro asiento no filtra: manda la sesión.
    respuesta = client.get(
        "/api/buscar",
        params={"q": "velez", "asiento": str(ASIENTO_B)},
        headers=headers,
    )
    assert [r["id"] for r in respuesta.json()["resultados"]] == [
        ids["cliente"],
        ids["expediente"],
        ids["encargo"],
    ]


@pytest.mark.parametrize("consulta", ["", " ", "a", "  a  ", "é"])
def test_buscar_consulta_corta(client, escenario_oficina, consulta):
    respuesta = client.get(
        "/api/buscar",
        params={"q": consulta},
        headers=auth(escenario_oficina.a_gestor_token),
    )
    assert respuesta.status_code == 400
    assert respuesta.json() == {"ok": False, "error": "CONSULTA_CORTA"}


def test_buscar_sin_q(client, escenario_oficina):
    respuesta = client.get(
        "/api/buscar", headers=auth(escenario_oficina.a_gestor_token)
    )
    assert respuesta.status_code == 400
    assert respuesta.json() == {"ok": False, "error": "CONSULTA_CORTA"}


def test_buscar_sin_sesion(client):
    assert client.get("/api/buscar", params={"q": "velez"}).status_code == 401


def test_buscar_treinta_resultados_y_orden_por_coleccion(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    for indice in range(25):
        assert _crear(client, token, "clientes", {"nombre": f"alfa cliente {indice}"}).status_code == 200
    for indice in range(15):
        assert (
            _crear(
                client,
                token,
                "expedientes",
                {"ref": f"ALFA-{indice:02d}", "titulo": f"alfa expediente {indice}"},
            ).status_code
            == 200
        )
    for indice in range(10):
        assert _crear(client, token, "encargos", {"titulo": f"alfa encargo {indice}"}).status_code == 200

    respuesta = client.get(
        "/api/buscar", params={"q": "alfa"}, headers=auth(token)
    )
    assert respuesta.status_code == 200
    resultados = respuesta.json()["resultados"]
    assert len(resultados) == 30
    assert [r["col"] for r in resultados[:25]] == ["clientes"] * 25
    assert [r["col"] for r in resultados[25:]] == ["expedientes"] * 5


def test_buscar_no_se_audita(client, escenario_oficina):
    from oficina_soporte import filas_ledger

    _sembrar_busqueda(client, escenario_oficina)
    antes = len(filas_ledger())
    respuesta = client.get(
        "/api/buscar",
        params={"q": "velez"},
        headers=auth(escenario_oficina.a_gestor_token),
    )
    assert respuesta.status_code == 200
    assert len(filas_ledger()) == antes


# ---------------------------------------------------------------------------
# Tope por ítem y ruta /api/tags
# ---------------------------------------------------------------------------


def test_tope_de_tres_megas_por_item(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    grande = "x" * (3 * 1024 * 1024 + 1)

    respuesta = _crear(client, token, "clientes", {"nombre": "Enorme", "notas": grande})
    assert respuesta.status_code == 413
    assert respuesta.json()["ok"] is False
    assert respuesta.json()["error"] == "ITEM_DEMASIADO_GRANDE"
    assert _listar(client, token, "clientes").json()["items"] == []

    pequeno = _crear(
        client,
        token,
        "clientes",
        {"nombre": "Pequeño", "notas": "x" * 1024},
    )
    assert pequeno.status_code == 200
    item_id = pequeno.json()["item"]["id"]

    respuesta = _actualizar(
        client, token, "clientes", item_id, {"notas": grande}
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "ITEM_DEMASIADO_GRANDE"
    assert _listar(client, token, "clientes").json()["items"][0]["notas"] == "x" * 1024


def test_api_tags_no_existe_y_no_se_inventa(client, escenario_oficina):
    """El legacy solo llama a ``/api/tags`` de Paperless (saliente, UrbaLex).

    No había ruta local ni comportamiento que portar. Se deja fijado el 404
    para que nadie confunda la ruta externa con una ruta de esta API; el tema
    pertenece a EX-19 (UrbaLex y evidencias).
    """
    respuesta = client.get(
        "/api/tags", headers=auth(escenario_oficina.a_gestor_token)
    )
    assert respuesta.status_code == 404
