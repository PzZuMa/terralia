"""EX-21 · CLI de agentes (crear, listar, revocar, ámbitos).

El CLI es el camino sancionado para dar de alta y revocar agentes: no hay
rutas HTTP de administración. El token se imprime **una sola vez** por stdout
y nunca aparece en logs, listados ni en el JSON del agente.
"""

from __future__ import annotations

import json
import re

from scripts import agentes_cli


def _token(salida: str) -> str:
    coincidencia = re.search(r"^TOKEN: (obra_ag_[A-Za-z0-9_-]+)$", salida, re.M)
    assert coincidencia, salida
    return coincidencia.group(1)


def test_crear_listar_ambitos_y_revocar(client, escenario_org, capsys):
    assert (
        agentes_cli.main(
            [
                "crear",
                "--nombre",
                "Bot del panel",
                "--asiento",
                "ORG-A",
                "--seccion",
                "Panel",
            ]
        )
        == 0
    )
    salida = capsys.readouterr().out
    assert salida.count("TOKEN:") == 1
    assert "hash" not in salida.lower()
    assert "sal" not in salida.lower()
    token = _token(salida)

    # El token recién impreso funciona contra la API.
    yo = client.get(
        "/api/agentes/yo", headers={"Authorization": f"Bearer {token}"}
    )
    assert yo.status_code == 200
    agente_id = yo.json()["agente"]["id"]
    assert yo.json()["ambitos"] == ["Panel"]

    assert agentes_cli.main(["listar", "--asiento", "ORG-A"]) == 0
    listado = capsys.readouterr().out
    assert agente_id in listado
    assert token not in listado
    assert "hash" not in listado.lower()

    assert (
        agentes_cli.main(
            [
                "ambitos",
                agente_id,
                "--anadir",
                "Mesa:*,Trazas",
                "--quitar",
                "Panel",
            ]
        )
        == 0
    )
    ambitos = capsys.readouterr().out
    assert "Mesa:*" in ambitos
    assert "Trazas" in ambitos
    assert "Panel" not in ambitos.split("ÁMBITOS FINALES:", 1)[-1]

    assert agentes_cli.main(["revocar", agente_id]) == 0
    revocado = capsys.readouterr().out
    assert agente_id in revocado
    assert token not in revocado

    despues = client.get(
        "/api/agentes/yo", headers={"Authorization": f"Bearer {token}"}
    )
    assert despues.status_code == 401


def test_crear_con_ambitos_explicitos(client, escenario_org, capsys):
    assert (
        agentes_cli.main(
            [
                "crear",
                "--nombre",
                "Bot de trazas",
                "--asiento",
                "ORG-A",
                "--ambitos",
                "Trazas,Vigilancia",
            ]
        )
        == 0
    )
    salida = capsys.readouterr().out
    token = _token(salida)
    yo = client.get(
        "/api/agentes/yo", headers={"Authorization": f"Bearer {token}"}
    ).json()
    assert yo["ambitos"] == ["Trazas", "Vigilancia"]


def test_errores_del_cli_no_imprimen_token(escenario_org, capsys):
    assert (
        agentes_cli.main(
            [
                "crear",
                "--nombre",
                "Bot roto",
                "--asiento",
                "ORG-A",
                "--seccion",
                "No existe",
            ]
        )
        == 1
    )
    error = capsys.readouterr()
    assert "SECCION_INVALIDA" in error.err
    assert "obra_ag_" not in error.out + error.err

    assert (
        agentes_cli.main(
            [
                "crear",
                "--nombre",
                "Bot roto",
                "--asiento",
                "NO-EXISTE",
                "--seccion",
                "Panel",
            ]
        )
        == 1
    )
    error = capsys.readouterr()
    assert "ASIENTO_INVALIDO" in error.err
    assert "obra_ag_" not in error.out + error.err

    assert (
        agentes_cli.main(
            [
                "crear",
                "--nombre",
                "Bot roto",
                "--asiento",
                "ORG-A",
                "--ambitos",
                "NoExiste",
            ]
        )
        == 1
    )
    error = capsys.readouterr()
    assert "AMBITO_INVALIDO" in error.err
    assert "obra_ag_" not in error.out + error.err


def test_listar_sin_agentes(escenario_org, capsys):
    assert agentes_cli.main(["listar", "--asiento", "ORG-B"]) == 0
    assert "(sin agentes)" in capsys.readouterr().out


def test_el_cli_no_imprime_secretos_en_json(client, escenario_org, capsys):
    assert (
        agentes_cli.main(
            [
                "crear",
                "--nombre",
                "Bot json",
                "--asiento",
                "ORG-A",
                "--seccion",
                "Panel",
            ]
        )
        == 0
    )
    salida = capsys.readouterr().out
    token = _token(salida)
    # El JSON del agente va antes de la línea TOKEN y no lleva hash/sal/token.
    antes_del_token = salida.split("TOKEN:", 1)[0]
    datos = json.loads(antes_del_token[antes_del_token.index("{") : antes_del_token.rindex("}") + 1])
    assert set(datos) == {"id", "nombre", "asiento", "ambitos", "seccion", "creadoEn", "ultimoUso", "revocado", "revocadoEn"}
    assert token not in json.dumps(datos)
    assert "hash" not in json.dumps(datos).lower()
