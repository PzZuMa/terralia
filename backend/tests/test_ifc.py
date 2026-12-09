"""EX-12 · parser SPF propio y ``POST /api/ifc/informe``.

Los valores están fijados por el fixture sancionado ``puente.ifc``: 5
elementos (1 IfcSpace + 3 IfcWall + 1 IfcSlab; la puerta no es candidata), 4
con cantidad, Salón 24,5 m², Muro fachada 6,2 m (NetLength), Muro interior
9,75 m², Losa 20 m², el muro sin cantidades queda en ``null`` y el GUID con
``$`` se lee entero. El nombre del Salón lleva un ``;`` dentro de comillas.

Decisión documentada: **no se usa ifcopenshell**. El wheel instala, pero mutila
los acentos (``Salón`` → ``Saln``) y no reproduce el contrato; el parser SPF es
Python puro y no añade dependencias.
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

AVISO_UNIDADES = (
    "El modelo no declara el metro SI como unidad de longitud: "
    "verifica las cantidades antes de usarlas."
)


def _elemento(informe: dict, prefijo: str) -> dict:
    return next(
        elemento
        for elemento in informe["elementos"]
        if (elemento.get("nombre") or "").startswith(prefijo)
    )


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


def test_parser_fixture_sancionado():
    from app.services.ifc_spf import inspeccionar_ifc

    informe = inspeccionar_ifc(CONTENIDO)
    assert len(informe["elementos"]) == 5
    assert informe["resumen"] == {"total": 5, "conCantidad": 4}
    assert informe["aviso"] is None

    salon = _elemento(informe, "Salón")
    assert salon["clase"] == "IfcSpace"
    assert salon["nombre"] == "Salón principal; Ampliado"
    assert salon["cantidad"] == pytest.approx(24.5)
    assert salon["unidad"] == "m²"
    assert salon["medida"] == "NetFloorArea"

    fachada = _elemento(informe, "Muro fachada")
    assert fachada["clase"] == "IfcWall"
    assert fachada["cantidad"] == pytest.approx(6.2)
    assert fachada["unidad"] == "m"
    assert fachada["medida"] == "NetLength"

    interior = _elemento(informe, "Muro interior")
    assert interior["clase"] == "IfcWall"
    assert interior["cantidad"] == pytest.approx(9.75)
    assert interior["unidad"] == "m²"

    sin = _elemento(informe, "Muro sin")
    assert sin["cantidad"] is None
    assert sin["unidad"] is None
    assert sin["medida"] is None

    losa = _elemento(informe, "Losa")
    assert losa["clase"] == "IfcSlab"
    assert losa["cantidad"] == pytest.approx(20.0)
    assert losa["unidad"] == "m²"

    guid = "2Z1$hcTs5DRwc8U3qQcJLA"
    assert any(elemento["guid"] == guid for elemento in informe["elementos"])
    assert not any("Puerta" in (elemento.get("nombre") or "") for elemento in informe["elementos"])
    # ``IfcWallStandardCase`` se lista como ``IfcWall``.
    assert fachada["clase"] == "IfcWall"


def test_parser_rechaza_cabecera_y_falta_de_data():
    from app.services.ifc_spf import ErrorIfc, inspeccionar_ifc

    with pytest.raises(ErrorIfc) as exc:
        inspeccionar_ifc(b"no soy un ifc")
    assert exc.value.codigo == "IFC_NO_LEGIBLE"

    with pytest.raises(ErrorIfc) as exc:
        inspeccionar_ifc(b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;")
    assert exc.value.codigo == "IFC_NO_LEGIBLE"


def test_parser_aviso_sin_metro_si():
    from app.services.ifc_spf import inspeccionar_ifc

    sin_metro = CONTENIDO.replace(b".METRE.", b".FOOT.")
    informe = inspeccionar_ifc(sin_metro)
    assert informe["aviso"] == AVISO_UNIDADES
    assert len(informe["elementos"]) == 5


def test_parser_prefiere_net_sobre_gross():
    from app.services.ifc_spf import inspeccionar_ifc

    texto = b"""ISO-10303-21;
HEADER;
ENDSEC;
DATA;
#1= IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#10= IFCSPACE('guid-space',$,'Sala',$,$,$,$,$,.ELEMENT.,$,$,$,$,$);
#20= IFCELEMENTQUANTITY('q1',$,'BaseQuantities',$,$,(#21,#22));
#21= IFCQUANTITYAREA('GrossFloorArea',$,$,10.0,$);
#22= IFCQUANTITYAREA('NetFloorArea',$,$,20.0,$);
#30= IFCRELDEFINESBYPROPERTIES('r1',$,$,$,(#10),#20);
ENDSEC;
END-ISO-10303-21;
"""
    informe = inspeccionar_ifc(texto)
    assert informe["elementos"][0]["cantidad"] == pytest.approx(20.0)
    assert informe["elementos"][0]["medida"] == "NetFloorArea"


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------


def test_endpoint_401_sin_sesion(client):
    assert client.post("/api/ifc/informe", content=CONTENIDO).status_code == 401


def test_endpoint_403_plataforma_sin_asiento(client, escenario_ex12):
    respuesta = client.post(
        "/api/ifc/informe",
        content=CONTENIDO,
        headers=auth(escenario_ex12.plataforma_token),
    )
    assert respuesta.status_code == 403


@pytest.mark.parametrize("rol", ("gestor", "estudio", "socio", "tecnico", "delineante", "operator"))
def test_endpoint_cualquier_rol_del_asiento(client, escenario_ex12, rol):
    respuesta = client.post(
        "/api/ifc/informe",
        content=CONTENIDO,
        headers=auth(escenario_ex12.tokens[rol]),
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["ok"] is True
    assert len(cuerpo["elementos"]) == 5
    assert cuerpo["resumen"] == {"total": 5, "conCantidad": 4}
    assert cuerpo["aviso"] is None


def test_endpoint_cuerpo_crudo_y_sin_fichero_guardado(
    client, escenario_ex12, tmp_path, monkeypatch
):
    monkeypatch.setenv("PLANOS_DIR", str(tmp_path / "planos"))
    monkeypatch.setenv("FREECAD_DIR", str(tmp_path / "freecad"))
    respuesta = client.post(
        "/api/ifc/informe",
        content=CONTENIDO,
        headers={
            **auth(escenario_ex12.tokens["gestor"]),
            "Content-Type": "application/octet-stream",
        },
    )
    assert respuesta.status_code == 200
    assert not list(tmp_path.rglob("*"))
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM bcf_modelos")).scalar_one() == 0


def test_endpoint_422_no_ifc(client, escenario_ex12):
    respuesta = client.post(
        "/api/ifc/informe",
        content=b"esto no es un ifc",
        headers=auth(escenario_ex12.tokens["gestor"]),
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "IFC_NO_LEGIBLE"


def test_endpoint_422_sin_data(client, escenario_ex12):
    respuesta = client.post(
        "/api/ifc/informe",
        content=b"ISO-10303-21;\nHEADER;\nENDSEC;\nEND-ISO-10303-21;",
        headers=auth(escenario_ex12.tokens["gestor"]),
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"] == "IFC_NO_LEGIBLE"


def test_endpoint_413_mas_de_8mb(client, escenario_ex12):
    grande = b"ISO-10303-21;\n" + b"x" * (8 * 1024 * 1024)
    respuesta = client.post(
        "/api/ifc/informe",
        content=grande,
        headers=auth(escenario_ex12.tokens["gestor"]),
    )
    assert respuesta.status_code == 413
    assert respuesta.json()["error"] == "IFC_DEMASIADO_GRANDE"
    assert respuesta.json()["detalle"] == "límite 8 MB"


def test_endpoint_no_escribe_ledger(client, escenario_ex12):
    """Es un POST de consulta: se excluye del ledger como calibrar/sugerencias."""
    respuesta = client.post(
        "/api/ifc/informe",
        content=CONTENIDO,
        headers=auth(escenario_ex12.tokens["gestor"]),
    )
    assert respuesta.status_code == 200
    assert filas_ledger() == []


def test_endpoint_no_expone_asiento_y_la_query_se_ignora(client, escenario_ex12):
    respuesta = client.post(
        f"/api/ifc/informe?asiento={escenario_ex12.b_gestor_id}",
        content=CONTENIDO,
        headers=auth(escenario_ex12.b_gestor_token),
    )
    assert respuesta.status_code == 200
    assert "asiento" not in respuesta.text
    assert respuesta.json()["resumen"]["total"] == 5
