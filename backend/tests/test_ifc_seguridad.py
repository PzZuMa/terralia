"""EX-12 · seguridad y límites de la inspección IFC.

El IFC es de solo lectura: no se persiste, no se guarda en disco y no se
audita (se clasifica como POST de consulta, como ``calibrar`` y
``sugerencias``). Cualquier rol del asiento puede inspeccionarlo; sin sesión
401 y el usuario de plataforma sin asiento 403. La query ``asiento`` se ignora
y las respuestas no llevan ``asiento_id``.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from ex12_soporte import auth
from oficina_soporte import filas_ledger
from sqlalchemy import text

from app.database.base import engine

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "ifc_ex12" / "puente.ifc"
CONTENIDO = FIXTURE.read_bytes()


def test_sin_sesion_401(client):
    assert client.post("/api/ifc/informe", content=CONTENIDO).status_code == 401


def test_plataforma_sin_asiento_403(client, escenario_ex12):
    respuesta = client.post(
        "/api/ifc/informe",
        content=CONTENIDO,
        headers=auth(escenario_ex12.plataforma_token),
    )
    assert respuesta.status_code == 403


def test_query_asiento_se_ignora_y_el_cuerpo_es_igual(client, escenario_ex12):
    token_a = escenario_ex12.tokens["gestor"]
    token_b = escenario_ex12.b_gestor_token
    a = client.post("/api/ifc/informe", content=CONTENIDO, headers=auth(token_a))
    b = client.post(
        f"/api/ifc/informe?asiento={escenario_ex12.a_gestor_id}",
        content=CONTENIDO,
        headers=auth(token_b),
    )
    assert a.status_code == b.status_code == 200
    assert a.json() == b.json()
    assert "asiento" not in a.text and "asiento" not in b.text


def test_no_persiste_ni_guarda_fichero(client, escenario_ex12, tmp_path, monkeypatch):
    monkeypatch.setenv("PLANOS_DIR", str(tmp_path / "planos"))
    monkeypatch.setenv("FREECAD_DIR", str(tmp_path / "freecad"))
    respuesta = client.post(
        "/api/ifc/informe",
        content=CONTENIDO,
        headers=auth(escenario_ex12.tokens["gestor"]),
    )
    assert respuesta.status_code == 200
    assert not list(tmp_path.rglob("*"))
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM bcf_modelos")).scalar_one() == 0


def test_ledger_vacio_tambien_con_401_y_422(client, escenario_ex12):
    assert client.post("/api/ifc/informe", content=CONTENIDO).status_code == 401
    assert (
        client.post(
            "/api/ifc/informe",
            content=b"no ifc",
            headers=auth(escenario_ex12.tokens["gestor"]),
        ).status_code
        == 422
    )
    assert filas_ledger() == []


@pytest.mark.parametrize("tamano", [8 * 1024 * 1024 + 1])
def test_limite_8mb(client, escenario_ex12, tamano):
    respuesta = client.post(
        "/api/ifc/informe",
        content=b"x" * tamano,
        headers=auth(escenario_ex12.tokens["gestor"]),
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "IFC_DEMASIADO_GRANDE"


def test_nombre_con_punto_y_coma_es_dato_no_html(client, escenario_ex12):
    respuesta = client.post(
        "/api/ifc/informe",
        content=CONTENIDO,
        headers=auth(escenario_ex12.tokens["gestor"]),
    )
    salon = next(
        elemento
        for elemento in respuesta.json()["elementos"]
        if (elemento.get("nombre") or "").startswith("Salón")
    )
    assert salon["nombre"] == "Salón principal; Ampliado"


def test_ifc_es_consulta_fuera_del_contrato_bcf(client, escenario_ex12):
    """Decisión: `/api/ifc` no entra en el módulo bcf ni necesita seed 0016.

    Resuelve `plataforma` como cualquier ruta no declarada, pero al ser POST de
    consulta no llega al ledger, así que el módulo no cambia el comportamiento.
    """
    from app.core.contratos import resolver_modulo

    assert resolver_modulo("/api/ifc/informe").id == "plataforma"
    assert resolver_modulo("/api/bcf/estado").id == "bcf"


def test_no_existe_otra_ruta_ifc(client, escenario_ex12):
    token = escenario_ex12.tokens["gestor"]
    assert client.get("/api/ifc/informe", headers=auth(token)).status_code == 405
    assert client.get("/api/ifc/modelos", headers=auth(token)).status_code == 404
    assert client.post("/api/ifc/modelos", headers=auth(token)).status_code == 404
