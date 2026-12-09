"""Especificación ejecutable de EX-07 · Horas y diario de obra.

Derivación clean-room de la fuente anterior (no se copia código):

* ``POST /api/horas`` recibe un cuerpo **plano** (sin envoltorio ``item``):
  ``{expedienteId?, fase?, tipo?, minutos?, nota?}``. Sin expediente y sin
  ``tipo === 'estructural'`` → 400 ``EXPEDIENTE_O_TIPO_REQUERIDO``. El
  expediente se valida contra el asiento de la sesión: inexistente y ajeno dan
  el mismo 404 ``EXPEDIENTE_NO_EXISTE``. Un UUID malformado es 422.
* Normalización: ``tipo`` solo es ``estructural`` si llega exactamente así; el
  resto se guarda como ``directa``. ``fase`` por defecto ``general`` (recorte
  60) y ``nota`` por defecto vacía (recorte 500). ``minutos`` es entero y se
  recorta a 1..1440; un valor no numérico o booleano es 422. ``usuarioId`` y
  ``usuario`` salen de la sesión y ``t`` lo pone el servidor.
* ``GET /api/horas`` devuelve ``{ok, horas, porExpediente, totalMinutos,
  totalSemana}``. ``horas`` son las últimas 100 de lo visible; los agregados
  se calculan sobre TODO lo visible. Un jefe (``socio``, ``estudio``,
  ``gestor``) ve el asiento completo; el resto solo lo suyo (``usuario_id``),
  con respaldo por la etiqueta ``usuario`` de las filas históricas importadas
  sin ``usuario_id``. Cada fila trae ``puedeBorrar`` calculado en servidor.
* ``DELETE /api/horas/<id>``: el jefe borra cualquiera del asiento y el autor
  la suya; un no-jefe no autor recibe 404 ``HORA_NO_EXISTE`` (sin revelar) y
  la fila sigue. Id ajeno, inexistente o malformado → 404. No hay PUT.
* ``/api/oficina/diarioobra`` conserva la forma del CRUD genérico:
  ``{ok, items}``, ``{ok, item}`` y ``{ok}``; el PUT fusiona preservando
  ``id``/``creadoEn`` y actualiza ``actualizadoEn``; 404 ``ITEM_NO_EXISTE``;
  tope de 3 MB por ítem → 413 ``ITEM_DEMASIADO_GRANDE``.
* Diario: ``texto`` obligatorio y no vacío; ``tipo`` es texto libre;
  ``fecha`` opcional (defecto: ahora del servidor); ``expedienteId`` opcional
  con validación cruzada; ``origen`` opcional; ``usuario`` SIEMPRE de la
  sesión (un ``usuario`` falso en el cuerpo se ignora).
* Fotos: adaptación del plan de exportación. El legacy guardaba dataURL dentro
  de la entrada y el tope de 3 MB era la única defensa; aquí el servidor
  decodifica, valida el MIME real por magic bytes (JPEG/PNG/WebP), guarda el
  binario en disco con un nombre generado por el servidor y registra la ruta
  en ``diario_adjuntos``. La respuesta nunca devuelve base64: metadatos
  ``{id, nombre, kb, url}``. Borrar/reemplazar la entrada no deja ficheros
  huérfanos.
"""

from __future__ import annotations

import base64
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import pytest
from oficina_soporte import ASIENTO_A, ASIENTO_B, GESTOR_A, auth, confirmar
from sqlalchemy import text

from app.database.base import engine

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl9sAAAAASUVORK5CYII="
)
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 96
WEBP = b"RIFF" + (108).to_bytes(4, "little") + b"WEBPVP8 " + b"\x00" * 96
GIF = b"GIF89a" + b"\x00" * 96

ETIQUETA_GESTOR = "gestor-oficina"
ETIQUETA_OPERADOR = "operador-oficina"


def _data_url(contenido: bytes, mime: str = "image/jpeg") -> str:
    return f"data:{mime};base64," + base64.b64encode(contenido).decode("ascii")


def _foto(nombre: str, contenido: bytes, mime: str = "image/jpeg") -> dict:
    return {"nombre": nombre, "datos": _data_url(contenido, mime), "kb": 1}


def _expediente(client, token: str, ref: str = "2026-700", titulo: str = "Base"):
    respuesta = client.post(
        "/api/oficina/expedientes",
        json={"item": {"ref": ref, "titulo": titulo}},
        headers=auth(token),
    )
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["item"]["id"]


def _hora(client, token: str, cuerpo: dict):
    return client.post("/api/horas", json=cuerpo, headers=auth(token))


def _listar_horas(client, token: str):
    return client.get("/api/horas", headers=auth(token))


def _borrar_hora(client, token: str | None, hora_id: str, confirmado: bool = True):
    headers = auth(token) if token else {}
    if confirmado:
        headers = confirmar(headers)
    return client.delete(f"/api/horas/{hora_id}", headers=headers)


def _diario(client, token: str, item: dict):
    return client.post(
        "/api/oficina/diarioobra", json={"item": item}, headers=auth(token)
    )


def _listar_diario(client, token: str, params: dict | None = None):
    return client.get(
        "/api/oficina/diarioobra", headers=auth(token), params=params
    )


def _actualizar_diario(client, token: str, item_id: str, item: dict):
    return client.put(
        f"/api/oficina/diarioobra/{item_id}",
        json={"item": item},
        headers=auth(token),
    )


def _borrar_diario(client, token: str | None, item_id: str, confirmado: bool = True):
    headers = auth(token) if token else {}
    if confirmado:
        headers = confirmar(headers)
    return client.delete(f"/api/oficina/diarioobra/{item_id}", headers=headers)


def _instante(valor: str) -> datetime:
    return datetime.fromisoformat(valor.replace("Z", "+00:00"))


def _ficheros(base) -> list:
    return [ruta for ruta in base.rglob("*") if ruta.is_file()]


@pytest.fixture
def adjuntos(tmp_path, monkeypatch):
    """Redirige el directorio de adjuntos: los tests nunca escriben en data/."""
    destino = tmp_path / "adjuntos"
    monkeypatch.setenv("DIARIO_ADJUNTOS_DIR", str(destino))
    return destino


# ---------------------------------------------------------------------------
# Horas: alta, normalización y validación cruzada
# ---------------------------------------------------------------------------


def test_horas_alta_forma_y_normalizacion(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    expediente = _expediente(client, token)

    respuesta = _hora(
        client,
        token,
        {
            "expedienteId": expediente,
            "fase": "f" * 70,
            "tipo": "ESTRUCTURAL",
            "minutos": 0,
            "nota": "n" * 600,
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    hora = cuerpo["hora"]
    uuid.UUID(hora["id"])
    assert hora["usuarioId"] == str(GESTOR_A)
    assert hora["usuario"] == ETIQUETA_GESTOR
    assert hora["expedienteId"] == expediente
    assert hora["fase"] == "f" * 60
    assert hora["tipo"] == "directa"  # solo el literal exacto es estructural
    assert hora["minutos"] == 1
    assert hora["nota"] == "n" * 500
    assert hora["puedeBorrar"] is True
    assert _instante(hora["t"]).tzinfo is not None
    assert "asientoId" not in hora and "asiento_id" not in hora

    # Estructural sin expediente: fase y nota por defecto, minutos recortados.
    estructural = _hora(client, token, {"tipo": "estructural", "minutos": 2000})
    assert estructural.status_code == 200, estructural.text
    datos = estructural.json()["hora"]
    assert datos["expedienteId"] is None
    assert datos["tipo"] == "estructural"
    assert datos["fase"] == "general"
    assert datos["nota"] == ""
    assert datos["minutos"] == 1440

    for minutos, esperado in ((1, 1), (-9, 1), ("45", 45), (1440, 1440), (1441, 1440)):
        respuesta = _hora(
            client, token, {"tipo": "estructural", "minutos": minutos}
        )
        assert respuesta.status_code == 200, (minutos, respuesta.text)
        assert respuesta.json()["hora"]["minutos"] == esperado


@pytest.mark.parametrize("minutos", [True, False, "no-es-un-numero", 1.5, None])
def test_horas_minutos_invalidos_son_422(client, escenario_oficina, minutos):
    respuesta = _hora(
        client,
        escenario_oficina.a_gestor_token,
        {"tipo": "estructural", "minutos": minutos},
    )
    assert respuesta.status_code == 422, (minutos, respuesta.text)
    assert _listar_horas(client, escenario_oficina.a_gestor_token).json()["horas"] == []


def test_horas_sin_expediente_ni_estructural_es_400(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    for cuerpo in (
        {},
        {"minutos": 30},
        {"fase": "visita", "tipo": "directa"},
        {"expedienteId": None, "tipo": "otra cosa"},
        {"expedienteId": "", "tipo": "directa"},
    ):
        respuesta = _hora(client, token, cuerpo)
        assert respuesta.status_code == 400, (cuerpo, respuesta.text)
        assert respuesta.json() == {
            "ok": False,
            "error": "EXPEDIENTE_O_TIPO_REQUERIDO",
        }
    assert _listar_horas(client, token).json()["horas"] == []


def test_horas_expediente_inexistente_o_ajeno_es_404(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    ajeno = _expediente(client, token_b, "2026-701", "Ajeno")

    for referencia in (str(uuid.uuid4()), ajeno):
        respuesta = _hora(
            client, token_a, {"expedienteId": referencia, "minutos": 30}
        )
        assert respuesta.status_code == 404, respuesta.text
        assert respuesta.json() == {"ok": False, "error": "EXPEDIENTE_NO_EXISTE"}

    malformado = _hora(
        client, token_a, {"expedienteId": "no-es-un-uuid", "minutos": 30}
    )
    assert malformado.status_code == 422


def test_horas_identidad_y_t_los_pone_el_servidor(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    impostado = str(uuid.uuid4())
    respuesta = _hora(
        client,
        token,
        {
            "tipo": "estructural",
            "minutos": 15,
            "usuarioId": impostado,
            "usuario": "impostor",
            "t": "2000-01-01T00:00:00Z",
            "id": impostado,
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    hora = respuesta.json()["hora"]
    assert hora["usuarioId"] == str(GESTOR_A)
    assert hora["usuario"] == ETIQUETA_GESTOR
    assert hora["id"] != impostado
    assert _instante(hora["t"]).year >= 2026


def test_horas_get_visibilidad_y_agregados(client, escenario_oficina):
    token_gestor = escenario_oficina.a_gestor_token
    token_operador = escenario_oficina.a_operador_token
    expediente = _expediente(client, token_gestor)

    _hora(client, token_gestor, {"expedienteId": expediente, "minutos": 60})
    _hora(client, token_gestor, {"expedienteId": expediente, "minutos": 30})
    _hora(client, token_gestor, {"tipo": "estructural", "minutos": 5})
    _hora(client, token_operador, {"tipo": "estructural", "minutos": 10})

    # El jefe ve todo el asiento.
    del_jefe = _listar_horas(client, token_gestor).json()
    assert del_jefe["ok"] is True
    assert len(del_jefe["horas"]) == 4
    assert del_jefe["porExpediente"] == {expediente: 90, "_estructural": 15}
    assert del_jefe["totalMinutos"] == 105
    assert del_jefe["totalSemana"] == 105
    assert all(fila["puedeBorrar"] is True for fila in del_jefe["horas"])

    # El operador solo ve lo suyo.
    del_operador = _listar_horas(client, token_operador).json()
    assert [fila["minutos"] for fila in del_operador["horas"]] == [10]
    assert del_operador["porExpediente"] == {"_estructural": 10}
    assert del_operador["totalMinutos"] == 10
    assert all(fila["puedeBorrar"] for fila in del_operador["horas"])

    # El parámetro ``asiento`` de la query se ignora: manda la sesión.
    cruzado = client.get(
        "/api/horas",
        params={"asiento": str(ASIENTO_B)},
        headers=auth(token_operador),
    ).json()
    assert [fila["minutos"] for fila in cruzado["horas"]] == [10]

    # El no autor no puede borrar la del jefe (puedeBorrar false).
    hora_gestor = del_jefe["horas"][0]
    respuesta = _borrar_hora(client, token_operador, hora_gestor["id"])
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "HORA_NO_EXISTE"}
    assert len(_listar_horas(client, token_gestor).json()["horas"]) == 4


def test_horas_filas_historicas_por_etiqueta(client, escenario_oficina):
    """Las filas importadas sin ``usuario_id`` se ven por la etiqueta ``usuario``."""
    historica_propia = uuid.uuid4()
    historica_ajena = uuid.uuid4()
    with engine.begin() as connection:
        for identificador, etiqueta, minutos in (
            (historica_propia, ETIQUETA_OPERADOR, 7),
            (historica_ajena, "otro-usuario", 11),
        ):
            connection.execute(
                text(
                    """
                    INSERT INTO horas (
                        id, asiento_id, usuario_id, usuario, expediente_id,
                        fase, tipo, minutos, nota, t
                    )
                    VALUES (
                        CAST(:id AS uuid), CAST(:asiento AS uuid), NULL, :usuario,
                        NULL, 'general', 'directa', :minutos, '', now()
                    )
                    """
                ),
                {
                    "id": str(identificador),
                    "asiento": str(ASIENTO_A),
                    "usuario": etiqueta,
                    "minutos": minutos,
                },
            )

    del_operador = _listar_horas(
        client, escenario_oficina.a_operador_token
    ).json()
    assert [fila["minutos"] for fila in del_operador["horas"]] == [7]
    assert del_operador["totalMinutos"] == 7
    assert del_operador["horas"][0]["puedeBorrar"] is True

    # El operador puede borrar la suya histórica; la ajena no existe para él.
    assert (
        _borrar_hora(
            client, escenario_oficina.a_operador_token, str(historica_propia)
        ).status_code
        == 200
    )
    respuesta = _borrar_hora(
        client, escenario_oficina.a_operador_token, str(historica_ajena)
    )
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "HORA_NO_EXISTE"}


def test_horas_ultimas_cien_y_total_semana(client, escenario_oficina):
    """``horas`` son las últimas 100; agregados y semana sobre todo lo visible."""
    token = escenario_oficina.a_gestor_token
    ahora = datetime.now(UTC)
    with engine.begin() as connection:
        for indice in range(101):
            connection.execute(
                text(
                    """
                    INSERT INTO horas (
                        id, asiento_id, usuario_id, usuario, expediente_id,
                        fase, tipo, minutos, nota, t
                    )
                    VALUES (
                        CAST(:id AS uuid), CAST(:asiento AS uuid), CAST(:usuario AS uuid),
                        :etiqueta, NULL, 'general', 'directa', 1, '', :t
                    )
                    """
                ),
                {
                    "id": str(uuid.uuid4()),
                    "asiento": str(ASIENTO_A),
                    "usuario": str(GESTOR_A),
                    "etiqueta": ETIQUETA_GESTOR,
                    "t": ahora - timedelta(minutes=200 - indice),
                },
            )
        # Fuera de la semana en curso: suma al total, no a la semana.
        connection.execute(
            text(
                """
                INSERT INTO horas (
                    id, asiento_id, usuario_id, usuario, expediente_id,
                    fase, tipo, minutos, nota, t
                )
                VALUES (
                    CAST(:id AS uuid), CAST(:asiento AS uuid), CAST(:usuario AS uuid),
                    :etiqueta, NULL, 'general', 'directa', 9, '', :t
                )
                """
            ),
            {
                "id": str(uuid.uuid4()),
                "asiento": str(ASIENTO_A),
                "usuario": str(GESTOR_A),
                "etiqueta": ETIQUETA_GESTOR,
                "t": ahora - timedelta(days=14),
            },
        )

    respuesta = _listar_horas(client, token).json()
    assert len(respuesta["horas"]) == 100
    assert respuesta["totalMinutos"] == 110
    assert respuesta["porExpediente"] == {"_estructural": 110}
    # La fila antigua no entra en la semana; las 101 recientes sí.
    assert respuesta["totalSemana"] == 101
    # La lista son las 100 más recientes (la más antigua de las 101 queda fuera).
    assert respuesta["horas"][0]["minutos"] == 1
    assert len({fila["id"] for fila in respuesta["horas"]}) == 100


def test_horas_delete_reglas_y_gate(client, escenario_oficina):
    token_gestor = escenario_oficina.a_gestor_token
    token_operador = escenario_oficina.a_operador_token

    del_admin = _hora(client, token_gestor, {"tipo": "estructural", "minutos": 20})
    id_admin = del_admin.json()["hora"]["id"]
    del_operador = _hora(
        client, token_operador, {"tipo": "estructural", "minutos": 30}
    )
    id_operador = del_operador.json()["hora"]["id"]

    # Sin gate humano no se borra (ni siquiera siendo jefe).
    sin_gate = _borrar_hora(client, token_gestor, id_admin, confirmado=False)
    assert sin_gate.status_code == 428
    assert sin_gate.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert len(_listar_horas(client, token_gestor).json()["horas"]) == 2

    # El operador no puede borrar la del jefe.
    ajena = _borrar_hora(client, token_operador, id_admin)
    assert ajena.status_code == 404
    assert ajena.json() == {"ok": False, "error": "HORA_NO_EXISTE"}
    assert len(_listar_horas(client, token_gestor).json()["horas"]) == 2

    # El autor borra la suya.
    propia = _borrar_hora(client, token_operador, id_operador)
    assert propia.status_code == 200
    assert propia.json() == {"ok": True, "borrado": id_operador}

    # El jefe borra cualquiera del asiento.
    del_jefe = _borrar_hora(client, token_gestor, id_admin)
    assert del_jefe.status_code == 200
    assert del_jefe.json() == {"ok": True, "borrado": id_admin}

    # Fantasma, malformado y de otro asiento: mismo 404 sin revelar. Un id con
    # «/» no es un segmento de ruta y cae en el 404 genérico (también 404).
    for identificador in (
        id_admin,
        "no-es-un-uuid",
        str(uuid.uuid4()),
    ):
        respuesta = _borrar_hora(
            client, token_gestor, quote(identificador, safe="")
        )
        assert respuesta.status_code == 404, (identificador, respuesta.status_code)
        assert respuesta.json() == {"ok": False, "error": "HORA_NO_EXISTE"}

    # Una hora de otro asiento no se puede borrar ni ver.
    ajeno = _hora(
        client, escenario_oficina.b_gestor_token, {"tipo": "estructural", "minutos": 5}
    ).json()["hora"]
    respuesta = _borrar_hora(client, token_gestor, ajeno["id"])
    assert respuesta.status_code == 404
    assert respuesta.json() == {"ok": False, "error": "HORA_NO_EXISTE"}
    assert len(
        _listar_horas(client, escenario_oficina.b_gestor_token).json()["horas"]
    ) == 1


def test_horas_no_tiene_put(client, escenario_oficina):
    token = escenario_oficina.a_gestor_token
    hora = _hora(client, token, {"tipo": "estructural", "minutos": 5}).json()["hora"]
    respuesta = client.put(
        f"/api/horas/{hora['id']}", json={"minutos": 60}, headers=auth(token)
    )
    assert respuesta.status_code in (404, 405), respuesta.status_code
    assert _listar_horas(client, token).json()["horas"][0]["minutos"] == 5


# ---------------------------------------------------------------------------
# Diario de obra: CRUD con la forma genérica del legacy
# ---------------------------------------------------------------------------


def test_diario_crud_forma_legacy(client, escenario_oficina, adjuntos):
    token = escenario_oficina.a_gestor_token
    expediente = _expediente(client, token)

    vacia = _listar_diario(client, token)
    assert vacia.status_code == 200
    assert vacia.json() == {"ok": True, "items": []}

    creada = _diario(
        client,
        token,
        {
            "tipo": "visita",
            "texto": "Cubierta al 80%, fontanero sin venir",
            "fecha": "2026-03-02T10:00:00Z",
            "expedienteId": expediente,
            "origen": "diario",
            "usuario": "impostor",
        },
    )
    assert creada.status_code == 200, creada.text
    item = creada.json()["item"]
    uuid.UUID(item["id"])
    assert item["tipo"] == "visita"
    assert item["texto"] == "Cubierta al 80%, fontanero sin venir"
    assert item["fecha"] == "2026-03-02T10:00:00Z"
    assert item["expedienteId"] == expediente
    assert item["origen"] == "diario"
    assert item["usuario"] == ETIQUETA_GESTOR  # nunca el del cuerpo
    assert item["fotos"] == []
    assert _instante(item["creadoEn"]).tzinfo is not None

    # Texto libre en ``tipo`` (el servidor no impone lista cerrada) y fecha
    # por defecto «ahora» del servidor.
    libre = _diario(client, token, {"tipo": "inspección rara", "texto": "x"})
    assert libre.status_code == 200
    sin_fecha = libre.json()["item"]
    assert sin_fecha["tipo"] == "inspección rara"
    assert abs((datetime.now(UTC) - _instante(sin_fecha["fecha"])).total_seconds()) < 60
    assert sin_fecha["expedienteId"] is None

    # El PUT fusiona, preserva id/creadoEn e ignora los campos de identidad.
    editada = _actualizar_diario(
        client,
        token,
        item["id"],
        {
            "id": str(uuid.uuid4()),
            "creadoEn": "2000-01-01T00:00:00Z",
            "usuario": "otro impostor",
            "texto": "Cubierta terminada",
        },
    )
    assert editada.status_code == 200, editada.text
    actualizada = editada.json()["item"]
    assert actualizada["id"] == item["id"]
    assert actualizada["creadoEn"] == item["creadoEn"]
    assert actualizada["usuario"] == ETIQUETA_GESTOR
    assert actualizada["texto"] == "Cubierta terminada"
    assert actualizada["tipo"] == "visita"
    assert _instante(actualizada["actualizadoEn"]) >= _instante(item["actualizadoEn"])

    # Sin gate no se borra; con gate sí.
    sin_gate = _borrar_diario(client, token, item["id"], confirmado=False)
    assert sin_gate.status_code == 428
    assert sin_gate.json() == {
        "ok": False,
        "error": "HUMAN_GATE_CONFIRMACION",
        "modulo": "oficina",
    }
    assert len(_listar_diario(client, token).json()["items"]) == 2

    borrada = _borrar_diario(client, token, item["id"])
    assert borrada.status_code == 200
    assert borrada.json() == {"ok": True}
    assert [fila["id"] for fila in _listar_diario(client, token).json()["items"]] == [
        sin_fecha["id"]
    ]

    fantasma = _borrar_diario(client, token, item["id"])
    assert fantasma.status_code == 404
    assert fantasma.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}

    malformado = _actualizar_diario(client, token, "no-es-un-uuid", {"texto": "x"})
    assert malformado.status_code == 404
    assert malformado.json() == {"ok": False, "error": "ITEM_NO_EXISTE"}


@pytest.mark.parametrize(
    "item",
    [
        {},
        {"texto": ""},
        {"texto": "   "},
        {"texto": None},
        {"texto": "x", "expedienteId": "no-es-un-uuid"},
    ],
)
def test_diario_obligatorios_y_expediente_invalido(client, escenario_oficina, item):
    respuesta = _diario(
        client, escenario_oficina.a_gestor_token, item
    )
    assert respuesta.status_code == 422, (item, respuesta.text)
    assert _listar_diario(
        client, escenario_oficina.a_gestor_token
    ).json()["items"] == []


def test_diario_expediente_inexistente_o_ajeno_es_404(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    ajeno = _expediente(client, token_b, "2026-702", "Ajeno")

    for referencia in (str(uuid.uuid4()), ajeno, ""):
        if referencia == "":
            # Cadena vacía de un <select> es «sin expediente», no un error.
            respuesta = _diario(client, token_a, {"texto": "x", "expedienteId": ""})
            assert respuesta.status_code == 200
            assert respuesta.json()["item"]["expedienteId"] is None
            _borrar_diario(client, token_a, respuesta.json()["item"]["id"])
            continue
        respuesta = _diario(
            client, token_a, {"texto": "x", "expedienteId": referencia}
        )
        assert respuesta.status_code == 404, respuesta.text
        assert respuesta.json() == {
            "ok": False,
            "error": "EXPEDIENTE_NO_EXISTE",
        }


def test_diario_aislamiento_por_sesion(client, escenario_oficina):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    item_a = _diario(client, token_a, {"texto": "SECRETO-A"}).json()["item"]
    item_b = _diario(client, token_b, {"texto": "SECRETO-B"}).json()["item"]

    assert [fila["id"] for fila in _listar_diario(client, token_a).json()["items"]] == [
        item_a["id"]
    ]
    # El parámetro asiento no filtra lo ajeno: manda la sesión.
    ajenos = _listar_diario(
        client, token_b, params={"asiento": str(ASIENTO_A)}
    ).json()["items"]
    assert [fila["id"] for fila in ajenos] == [item_b["id"]]

    assert _actualizar_diario(
        client, token_b, item_a["id"], {"texto": "HACKED"}
    ).status_code == 404
    assert _borrar_diario(client, token_b, item_a["id"]).status_code == 404
    assert _listar_diario(client, token_a).json()["items"][0]["texto"] == "SECRETO-A"


# ---------------------------------------------------------------------------
# Fotos: disco, metadatos, descarga y limpieza
# ---------------------------------------------------------------------------


def test_diario_fotos_se_guardan_en_disco_y_no_devuelven_base64(
    client, escenario_oficina, adjuntos
):
    token = escenario_oficina.a_gestor_token
    respuesta = _diario(
        client,
        token,
        {
            "texto": "Con dos fotos",
            "fotos": [
                _foto("primera.jpg", JPEG, "image/jpeg"),
                _foto("segunda.png", PNG, "image/png"),
            ],
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.text
    assert "base64" not in cuerpo and "data:image" not in cuerpo
    item = respuesta.json()["item"]
    assert len(item["fotos"]) == 2
    for foto in item["fotos"]:
        assert set(foto) == {"id", "nombre", "kb", "url"}
        assert foto["url"] == (
            f"/api/oficina/diarioobra/{item['id']}/adjuntos/{foto['id']}"
        )
        assert isinstance(foto["kb"], int)
    assert {foto["nombre"] for foto in item["fotos"]} == {"primera.jpg", "segunda.png"}

    ficheros = _ficheros(adjuntos)
    assert len(ficheros) == 2
    # El nombre del disco lo genera el servidor, nunca el del cliente.
    assert all(f.name not in {"primera.jpg", "segunda.png"} for f in ficheros)

    for foto, contenido, mime in (
        (item["fotos"][0], JPEG, "image/jpeg"),
        (item["fotos"][1], PNG, "image/png"),
    ):
        descarga = client.get(foto["url"], headers=auth(token))
        assert descarga.status_code == 200, descarga.text
        assert descarga.headers["content-type"].split(";")[0] == mime
        assert descarga.headers["content-disposition"].startswith("attachment")
        assert descarga.content == contenido

    # Borrar la entrada elimina sus ficheros: no quedan huérfanos.
    assert _borrar_diario(client, token, item["id"]).status_code == 200
    assert _ficheros(adjuntos) == []


def test_diario_nombre_malicioso_no_escapa_del_directorio(
    client, escenario_oficina, adjuntos
):
    token = escenario_oficina.a_gestor_token
    respuesta = _diario(
        client,
        token,
        {
            "texto": "Foto con nombre malicioso",
            "fotos": [_foto("../../evil.jpg", JPEG)],
        },
    )
    assert respuesta.status_code == 200, respuesta.text
    item = respuesta.json()["item"]
    assert len(item["fotos"]) == 1
    assert not (adjuntos.parent / "evil.jpg").exists()
    assert all(adjuntos in ruta.parents for ruta in _ficheros(adjuntos))
    descarga = client.get(item["fotos"][0]["url"], headers=auth(token))
    assert descarga.status_code == 200
    assert ".." not in descarga.headers["content-disposition"]


@pytest.mark.parametrize(
    "contenido, mime",
    [
        (GIF, "image/gif"),
        (b"no es una imagen", "image/jpeg"),
        (b"<?php echo 1; ?>", "image/png"),
    ],
)
def test_diario_mime_real_invalido_es_422(
    client, escenario_oficina, adjuntos, contenido, mime
):
    respuesta = _diario(
        client,
        escenario_oficina.a_gestor_token,
        {"texto": "Foto falsa", "fotos": [_foto("falsa.jpg", contenido, mime)]},
    )
    assert respuesta.status_code == 422, respuesta.text
    assert _listar_diario(
        client, escenario_oficina.a_gestor_token
    ).json()["items"] == []
    assert _ficheros(adjuntos) == []


def test_diario_base64_invalido_es_422(client, escenario_oficina, adjuntos):
    respuesta = _diario(
        client,
        escenario_oficina.a_gestor_token,
        {
            "texto": "Foto corrupta",
            "fotos": [{"nombre": "x.jpg", "datos": "data:image/jpeg;base64,@@@@"}],
        },
    )
    assert respuesta.status_code == 422
    assert _ficheros(adjuntos) == []


def test_diario_mas_de_tres_fotos_es_422_sin_recortar(
    client, escenario_oficina, adjuntos
):
    token = escenario_oficina.a_gestor_token
    fotos = [_foto(f"foto-{indice}.jpg", JPEG) for indice in range(4)]
    respuesta = _diario(client, token, {"texto": "Cuatro fotos", "fotos": fotos})
    assert respuesta.status_code == 422
    assert _listar_diario(client, token).json()["items"] == []
    assert _ficheros(adjuntos) == []


def test_diario_put_reemplaza_fotos_y_limpia_las_que_sobran(
    client, escenario_oficina, adjuntos
):
    token = escenario_oficina.a_gestor_token
    creada = _diario(
        client,
        token,
        {
            "texto": "Dos fotos",
            "fotos": [
                _foto("uno.jpg", JPEG),
                _foto("dos.png", PNG, "image/png"),
            ],
        },
    ).json()["item"]
    assert len(_ficheros(adjuntos)) == 2
    ids_originales = {foto["id"] for foto in creada["fotos"]}

    reemplazada = _actualizar_diario(
        client, token, creada["id"], {"fotos": [_foto("tres.webp", WEBP, "image/webp")]}
    )
    assert reemplazada.status_code == 200, reemplazada.text
    actualizada = reemplazada.json()["item"]
    assert len(actualizada["fotos"]) == 1
    assert actualizada["fotos"][0]["nombre"] == "tres.webp"
    assert actualizada["fotos"][0]["id"] not in ids_originales
    assert len(_ficheros(adjuntos)) == 1

    # Las antiguas URL ya no existen.
    for foto_id in ids_originales:
        antigua = client.get(
            f"/api/oficina/diarioobra/{creada['id']}/adjuntos/{foto_id}",
            headers=auth(token),
        )
        assert antigua.status_code == 404
        assert antigua.json() == {"ok": False, "error": "ADJUNTO_NO_EXISTE"}

    # ``fotos: null`` vacía el conjunto y borra los ficheros.
    vaciada = _actualizar_diario(client, token, creada["id"], {"fotos": None})
    assert vaciada.status_code == 200
    assert vaciada.json()["item"]["fotos"] == []
    assert _ficheros(adjuntos) == []

    # Un PUT con más de 3 fotos no recorta en silencio.
    respuesta = _actualizar_diario(
        client,
        token,
        creada["id"],
        {"fotos": [_foto(f"x-{indice}.jpg", JPEG) for indice in range(4)]},
    )
    assert respuesta.status_code == 422
    assert _listar_diario(client, token).json()["items"][0]["fotos"] == []


def test_diario_adjunto_ajeno_inexistente_o_fichero_ausente_es_404(
    client, escenario_oficina, adjuntos
):
    token_a = escenario_oficina.a_gestor_token
    token_b = escenario_oficina.b_gestor_token
    item = _diario(
        client,
        token_a,
        {"texto": "Con foto", "fotos": [_foto("foto.jpg", JPEG)]},
    ).json()["item"]
    foto = item["fotos"][0]

    # Otro asiento: no existe para él.
    ajeno = client.get(foto["url"], headers=auth(token_b))
    assert ajeno.status_code == 404
    assert ajeno.json() == {"ok": False, "error": "ADJUNTO_NO_EXISTE"}

    # Adjunto inexistente y uuid malformado.
    for adjunto_id in (str(uuid.uuid4()), "no-es-un-uuid"):
        respuesta = client.get(
            f"/api/oficina/diarioobra/{item['id']}/adjuntos/{adjunto_id}",
            headers=auth(token_a),
        )
        assert respuesta.status_code == 404
        assert respuesta.json() == {"ok": False, "error": "ADJUNTO_NO_EXISTE"}

    # El fichero desaparecido del disco también es 404, no un 500.
    for ruta in _ficheros(adjuntos):
        ruta.unlink()
    ausente = client.get(foto["url"], headers=auth(token_a))
    assert ausente.status_code == 404
    assert ausente.json() == {"ok": False, "error": "ADJUNTO_NO_EXISTE"}


def test_diario_tope_de_tres_megas_antes_de_decodificar(
    client, escenario_oficina, adjuntos
):
    token = escenario_oficina.a_gestor_token
    enorme = b"\xff\xd8\xff\xe0" + b"0" * (3 * 1024 * 1024 + 1024)
    respuesta = _diario(
        client,
        token,
        {"texto": "Foto enorme", "fotos": [_foto("enorme.jpg", enorme)]},
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "ITEM_DEMASIADO_GRANDE"
    assert _ficheros(adjuntos) == []

    texto_enorme = _diario(client, token, {"texto": "x" * (3 * 1024 * 1024 + 1)})
    assert texto_enorme.status_code == 413
    assert texto_enorme.json()["error"] == "ITEM_DEMASIADO_GRANDE"
