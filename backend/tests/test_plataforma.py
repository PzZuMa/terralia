"""EX-26 · Backoffice de plataforma: contrato funcional.

Especificación escrita antes del router. Cubre el alta de estudio + primer
gestor en una transacción, el CRUD de usuarios, la asignación, el reset de
contraseña, la baja lógica, los listados, la búsqueda, el estudio inactivo y
la protección del último admin de plataforma.

Decisión de adaptación documentada: el rol operativo se llama ``operator`` en
todo el backend existente; la API acepta ``operador`` como alias y lo guarda
como ``operator``.
"""

from __future__ import annotations

import json
import re

from plataforma_soporte import (
    ASIENTO_A,
    ASIENTO_B,
    ASIENTO_INACTIVO,
    CLAVE,
    CODIGO_GESTOR_A,
    EMAIL_GESTOR_A,
    EMAIL_GESTOR_B,
    EMAIL_GESTOR_INACTIVO,
    EMAIL_PLATAFORMA,
    GESTOR_A,
    GESTOR_B,
    PLATAFORMA,
    auth,
    filas_ledger,
)
from sqlalchemy import select

from app.core.security import verify_password
from app.database.base import SessionLocal
from app.models.asiento import Asiento
from app.models.oficina import Cliente
from app.models.platform_admin import PlatformAdmin
from app.models.user import User

RUTA = "/api/plataforma"


def _crear_estudio(
    client,
    headers,
    *,
    codigo: str = "EX26-01",
    nombre: str = "Estudio EX26",
    email: str = "nuevo-gestor-ex26@terralia.es",
    full_name: str = "Nuevo Gestor EX26",
    password: str = "clave-nueva-123",
):
    return client.post(
        f"{RUTA}/estudios",
        headers=headers,
        json={
            "codigo": codigo,
            "nombre": nombre,
            "gestor": {
                "email": email,
                "full_name": full_name,
                "password": password,
            },
        },
    )


def _crear_estudio_simple(client, headers, *, nombre: str, codigo: str | None = None):
    cuerpo: dict[str, str] = {"nombre": nombre}
    if codigo is not None:
        cuerpo["codigo"] = codigo
    return client.post(f"{RUTA}/estudios", headers=headers, json=cuerpo)


def _crear_usuario(
    client,
    headers,
    asiento_id,
    *,
    email: str = "usuario-nuevo-ex26@terralia.es",
    full_name: str = "Usuario Nuevo EX26",
    password: str = "clave-usuario-123",
    role: str = "tecnico",
):
    return client.post(
        f"{RUTA}/estudios/{asiento_id}/usuarios",
        headers=headers,
        json={
            "email": email,
            "full_name": full_name,
            "password": password,
            "role": role,
        },
    )


def _usuario(email: str) -> User | None:
    with SessionLocal() as db:
        return db.scalar(select(User).where(User.email == email.lower()))


def _error(respuesta) -> str:
    return respuesta.json().get("error", "")


# ---------------------------------------------------------------------------
# Alta de estudio + primer gestor
# ---------------------------------------------------------------------------


def test_crear_estudio_y_primer_gestor_en_una_transaccion(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = _crear_estudio(client, headers)

    assert respuesta.status_code == 201, respuesta.text
    datos = respuesta.json()
    assert datos["codigo"] == "EX26-01"
    assert datos["nombre"] == "Estudio EX26"
    assert datos["activo"] is True
    assert datos["usuarios"] == 1
    assert datos["usuarios_activos"] == 1
    assert "password" not in respuesta.text
    assert "hashed_password" not in respuesta.text

    with SessionLocal() as db:
        asiento = db.scalar(select(Asiento).where(Asiento.codigo == "EX26-01"))
        assert asiento is not None and asiento.activo is True
        gestor = db.scalar(select(User).where(User.email == "nuevo-gestor-ex26@terralia.es"))
        assert gestor is not None
        assert gestor.role == "gestor"
        assert gestor.is_active is True
        assert gestor.asiento_id == asiento.id
        assert verify_password("clave-nueva-123", gestor.hashed_password)

    # El gestor creado puede iniciar sesión y operar su oficina.
    login = client.post(
        "/api/auth/login",
        json={"email": "nuevo-gestor-ex26@terralia.es", "password": "clave-nueva-123"},
    )
    assert login.status_code == 200, login.text
    nuevo_headers = auth(login.json()["access_token"])
    me = client.get("/api/asientos/me", headers=nuevo_headers)
    assert me.status_code == 200, me.text
    assert me.json()["codigo"] == "EX26-01"

    # La mutación queda auditada con módulo plataforma y sin secretos.
    eventos = [fila for fila in filas_ledger() if fila["ruta"] == f"{RUTA}/estudios"]
    assert [fila["evento"] for fila in eventos] == ["intent", "result"]
    assert all(fila["modulo"] == "plataforma" for fila in eventos)
    assert all(fila["actor_id"] == PLATAFORMA for fila in eventos)
    assert all(fila["asiento_id"] is None for fila in eventos)
    assert eventos[-1]["estado"] == 201
    serializado = json.dumps(eventos, default=str)
    assert "clave-nueva-123" not in serializado
    assert "$2b$" not in serializado


def test_codigo_duplicado_409_y_rollback_completo(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    assert _crear_estudio(client, headers).status_code == 201

    respuesta = _crear_estudio(
        client,
        headers,
        codigo="EX26-01",
        email="otro-gestor-ex26@terralia.es",
    )
    assert respuesta.status_code == 409
    assert _error(respuesta) == "ESTUDIO_YA_EXISTE"
    # No queda un usuario huérfano ni un segundo asiento.
    assert _usuario("otro-gestor-ex26@terralia.es") is None
    with SessionLocal() as db:
        assert db.scalar(select(Asiento).where(Asiento.codigo == "EX26-01")) is not None
        assert (
            db.scalar(select(Asiento).where(Asiento.codigo == "EX26-01")).nombre == "Estudio EX26"
        )


def test_email_duplicado_409_y_rollback_completo(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = _crear_estudio(
        client,
        headers,
        codigo="EX26-DUP",
        email=EMAIL_GESTOR_A.upper(),
    )
    assert respuesta.status_code == 409
    assert _error(respuesta) == "USUARIO_YA_EXISTE"
    with SessionLocal() as db:
        assert db.scalar(select(Asiento).where(Asiento.codigo == "EX26-DUP")) is None


def test_normaliza_codigo_y_email(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = _crear_estudio(
        client,
        headers,
        codigo="  ex26-norm  ",
        nombre="  Estudio Normalizado  ",
        email="Gestor.Norm@Terralia.ES",
    )
    assert respuesta.status_code == 201, respuesta.text
    datos = respuesta.json()
    assert datos["codigo"] == "EX26-NORM"
    assert datos["nombre"] == "Estudio Normalizado"
    with SessionLocal() as db:
        usuario = db.scalar(select(User).where(User.email == "gestor.norm@terralia.es"))
        assert usuario is not None
        assert usuario.asiento_id == datos["id"] or str(usuario.asiento_id) == datos["id"]


def test_crear_estudio_sin_gestor_genera_codigo(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = _crear_estudio_simple(client, headers, nombre="  Estudio Sin Gestor  ")

    assert respuesta.status_code == 201, respuesta.text
    datos = respuesta.json()
    assert datos["nombre"] == "Estudio Sin Gestor"
    # Slug del nombre, en mayúsculas y válido para el CHECK de la tabla.
    assert datos["codigo"] == "ESTUDIO-SIN-GESTOR"
    assert datos["activo"] is True
    assert datos["usuarios"] == 0
    assert datos["usuarios_activos"] == 0

    with SessionLocal() as db:
        asiento = db.get(Asiento, datos["id"])
        assert asiento is not None
        assert asiento.codigo == "ESTUDIO-SIN-GESTOR"
        assert db.scalar(select(User.id).where(User.asiento_id == asiento.id)) is None


def test_codigo_autogenerado_es_unico_y_admite_acentos(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)

    primero = _crear_estudio_simple(client, headers, nombre="Estudio Ávila Ñandú")
    segundo = _crear_estudio_simple(client, headers, nombre="Estudio Ávila Ñandú")
    assert primero.status_code == 201, primero.text
    assert segundo.status_code == 201, segundo.text
    assert primero.json()["codigo"] == "ESTUDIO-AVILA-NANDU"
    assert segundo.json()["codigo"] == "ESTUDIO-AVILA-NANDU-2"

    corto = _crear_estudio_simple(client, headers, nombre="AB")
    assert corto.status_code == 201, corto.text
    assert corto.json()["codigo"] == "ESTU"


def test_codigo_manual_sigue_siendo_opcional(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = _crear_estudio_simple(
        client, headers, nombre="Estudio Heredado", codigo=" estU-0042 "
    )
    assert respuesta.status_code == 201, respuesta.text
    assert respuesta.json()["codigo"] == "ESTU-0042"


# ---------------------------------------------------------------------------
# Usuarios de estudio
# ---------------------------------------------------------------------------


def test_crear_usuario_de_estudio_asignado(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = _crear_usuario(client, headers, ASIENTO_A, email="Tecnico.Nuevo@Terralia.ES")

    assert respuesta.status_code == 201, respuesta.text
    datos = respuesta.json()
    assert datos["email"] == "tecnico.nuevo@terralia.es"
    assert datos["role"] == "tecnico"
    assert datos["asiento_id"] == str(ASIENTO_A)
    assert datos["asiento_codigo"] == "PLA-A"
    assert datos["is_active"] is True
    assert "hashed_password" not in respuesta.text

    usuario = _usuario("tecnico.nuevo@terralia.es")
    assert usuario is not None and usuario.asiento_id == ASIENTO_A


def test_roles_validos_y_alias_operador(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    for indice, rol in enumerate(
        ("socio", "estudio", "gestor", "tecnico", "delineante", "operador")
    ):
        respuesta = _crear_usuario(
            client,
            headers,
            ASIENTO_A,
            email=f"rol-{indice}-ex26@terralia.es",
            role=rol,
        )
        assert respuesta.status_code == 201, (rol, respuesta.text)
    # ``operador`` es el alias español del rol canónico ``operator``.
    operador = _usuario("rol-5-ex26@terralia.es")
    assert operador is not None and operador.role == "operator"

    invalido = _crear_usuario(
        client,
        headers,
        ASIENTO_A,
        email="rol-invalido-ex26@terralia.es",
        role="superadmin",
    )
    assert invalido.status_code == 422
    assert _error(invalido) == "ROL_INVALIDO"
    assert _usuario("rol-invalido-ex26@terralia.es") is None


def test_crear_usuario_en_estudio_inexistente_404(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = _crear_usuario(client, headers, "00000000-0000-4000-8000-000000000099")
    assert respuesta.status_code == 404
    assert _error(respuesta) == "ESTUDIO_NO_EXISTE"


# ---------------------------------------------------------------------------
# Códigos de acceso por usuario
# ---------------------------------------------------------------------------


def test_crear_usuarios_genera_codigos_unicos_por_estudio(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)

    primero = _crear_usuario(client, headers, ASIENTO_A, email="codigo-1-ex26@terralia.es")
    segundo = _crear_usuario(client, headers, ASIENTO_A, email="codigo-2-ex26@terralia.es")
    assert primero.status_code == 201, primero.text
    assert segundo.status_code == 201, segundo.text

    codigo_1 = primero.json()["codigo"]
    codigo_2 = segundo.json()["codigo"]
    assert re.fullmatch(r"TER-PLA-A-[A-Z0-9]{10}", codigo_1)
    assert re.fullmatch(r"TER-PLA-A-[A-Z0-9]{10}", codigo_2)
    assert codigo_1 != codigo_2


def test_crear_admin_de_plataforma_genera_codigo_plat(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = client.post(
        f"{RUTA}/admins",
        headers=headers,
        json={
            "email": "codigo-plataforma-ex26@terralia.es",
            "full_name": "Gestor Código",
            "password": "clave-codigo-123",
        },
    )
    assert respuesta.status_code == 201, respuesta.text
    assert re.fullmatch(r"TER-PLAT-[A-Z0-9]{10}", respuesta.json()["codigo"])
    assert respuesta.json()["role"] == "platform_admin"
    assert respuesta.json()["asiento_id"] is None


def test_codigo_del_gestor_creado_con_el_estudio_usa_su_codigo(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = _crear_estudio(
        client,
        headers,
        codigo="EX26-COD",
        nombre="Estudio Código",
        email="gestor-codigo-ex26@terralia.es",
        password="clave-codigo-123",
    )
    assert respuesta.status_code == 201, respuesta.text

    with SessionLocal() as db:
        usuario = db.scalar(select(User).where(User.email == "gestor-codigo-ex26@terralia.es"))
    assert usuario is not None
    assert re.fullmatch(r"TER-EX26-COD-[A-Z0-9]{10}", usuario.codigo or "")


def test_login_con_codigo_de_acceso(client, escenario_plataforma):
    # El fixture ya trae un código conocido y persistido.
    login_fixture = client.post("/api/auth/login-codigo", json={"codigo": CODIGO_GESTOR_A.lower()})
    assert login_fixture.status_code == 200, login_fixture.text
    headers_fixture = auth(login_fixture.json()["access_token"])
    assert client.get("/api/auth/me", headers=headers_fixture).status_code == 200

    headers = auth(escenario_plataforma.plataforma_token)
    creado = _crear_usuario(client, headers, ASIENTO_A, email="login-codigo-ex26@terralia.es")
    assert creado.status_code == 201
    codigo = creado.json()["codigo"]

    login = client.post("/api/auth/login-codigo", json={"codigo": codigo})
    assert login.status_code == 200, login.text
    assert login.json()["access_token"]

    incorrecto = client.post("/api/auth/login-codigo", json={"codigo": "TER-PLA-A-NOEXISTE00"})
    assert incorrecto.status_code == 401

    # El código es una credencial: no debe aparecer en el ledger.
    eventos = [fila for fila in filas_ledger() if fila["ruta"] == "/api/auth/login-codigo"]
    assert eventos
    assert codigo not in json.dumps(eventos, default=str)


def test_no_se_crea_usuario_de_estudio_sin_asiento(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = client.post(
        f"{RUTA}/usuarios",
        headers=headers,
        json={
            "email": "huerfano-ex26@terralia.es",
            "full_name": "Huérfano",
            "password": "clave-huerfano-123",
            "role": "tecnico",
        },
    )
    # ``asiento_id`` es obligatorio en el esquema: no existe un usuario de
    # estudio sin estudio.
    assert respuesta.status_code == 422
    assert _usuario("huerfano-ex26@terralia.es") is None


# ---------------------------------------------------------------------------
# Estudios: listado, detalle y edición
# ---------------------------------------------------------------------------


def test_listar_estudios_con_recuentos(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = client.get(f"{RUTA}/estudios", headers=headers)
    assert respuesta.status_code == 200, respuesta.text
    estudios = {item["codigo"]: item for item in respuesta.json()}
    assert set(estudios) == {"PLA-A", "PLA-B", "PLA-C"}
    assert estudios["PLA-A"]["usuarios"] == 6
    assert estudios["PLA-A"]["usuarios_activos"] == 6
    assert estudios["PLA-A"]["activo"] is True
    assert estudios["PLA-C"]["activo"] is False


def test_detalle_y_patch_de_estudio(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    detalle = client.get(f"{RUTA}/estudios/{ASIENTO_A}", headers=headers)
    assert detalle.status_code == 200
    assert detalle.json()["codigo"] == "PLA-A"
    assert detalle.json()["usuarios"] == 6

    assert client.get(f"{RUTA}/estudios/no-es-uuid", headers=headers).status_code == 404
    inexistente = client.get(
        f"{RUTA}/estudios/00000000-0000-4000-8000-000000000099", headers=headers
    )
    assert inexistente.status_code == 404
    assert _error(inexistente) == "ESTUDIO_NO_EXISTE"

    cambio = client.patch(
        f"{RUTA}/estudios/{ASIENTO_A}",
        headers=headers,
        json={"nombre": "Asiento A renombrado", "activo": False},
    )
    assert cambio.status_code == 200, cambio.text
    assert cambio.json()["nombre"] == "Asiento A renombrado"
    assert cambio.json()["activo"] is False

    vacio = client.patch(f"{RUTA}/estudios/{ASIENTO_A}", headers=headers, json={})
    assert vacio.status_code == 422
    assert _error(vacio) == "ESTUDIO_SIN_CAMBIOS"


def test_resumen_de_borrado_de_estudio(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    with SessionLocal() as db:
        db.add(Cliente(asiento_id=ASIENTO_A, nombre="Cliente que se borrará"))
        db.commit()

    respuesta = client.get(f"{RUTA}/estudios/{ASIENTO_A}/borrado", headers=headers)
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["codigo"] == "PLA-A"
    assert datos["usuarios"] == 6
    assert datos["total_registros"] == 7
    secciones = {seccion["tabla"]: seccion["cantidad"] for seccion in datos["secciones"]}
    assert secciones["users"] == 6
    assert secciones["clientes"] == 1
    assert all(seccion["cantidad"] > 0 for seccion in datos["secciones"])

    inexistente = client.get(
        f"{RUTA}/estudios/00000000-0000-4000-8000-000000000099/borrado",
        headers=headers,
    )
    assert inexistente.status_code == 404
    assert _error(inexistente) == "ESTUDIO_NO_EXISTE"


def test_borrado_de_estudio_exige_codigo_y_elimina_sus_datos(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    with SessionLocal() as db:
        cliente = Cliente(asiento_id=ASIENTO_A, nombre="Cliente efímero")
        db.add(cliente)
        db.commit()
        db.refresh(cliente)
        cliente_id = cliente.id

    sin_confirmar = client.delete(f"{RUTA}/estudios/{ASIENTO_A}", headers=headers)
    assert sin_confirmar.status_code == 422

    incorrecto = client.delete(
        f"{RUTA}/estudios/{ASIENTO_A}",
        headers=headers,
        params={"confirmar": "OTRO-CODIGO"},
    )
    assert incorrecto.status_code == 409
    assert _error(incorrecto) == "CONFIRMACION_INCORRECTA"
    with SessionLocal() as db:
        assert db.get(Asiento, ASIENTO_A) is not None

    borrado = client.delete(
        f"{RUTA}/estudios/{ASIENTO_A}",
        headers=headers,
        params={"confirmar": "  pla-a  "},
    )
    assert borrado.status_code == 204, borrado.text
    assert borrado.text == ""

    with SessionLocal() as db:
        assert db.get(Asiento, ASIENTO_A) is None
        assert db.get(Cliente, cliente_id) is None
        assert db.scalar(select(User).where(User.asiento_id == ASIENTO_A)) is None
        # Los otros estudios y los admins de plataforma no se tocan.
        assert db.get(Asiento, ASIENTO_B) is not None
        assert db.get(User, GESTOR_B) is not None
        assert db.get(PlatformAdmin, PLATAFORMA) is not None

    repetido = client.delete(
        f"{RUTA}/estudios/{ASIENTO_A}",
        headers=headers,
        params={"confirmar": "PLA-A"},
    )
    assert repetido.status_code == 404
    assert _error(repetido) == "ESTUDIO_NO_EXISTE"


# ---------------------------------------------------------------------------
# Usuarios: listado, búsqueda y edición
# ---------------------------------------------------------------------------


def test_listado_global_y_busqueda_de_usuarios(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)

    por_asiento = client.get(
        f"{RUTA}/usuarios", headers=headers, params={"asiento_id": str(ASIENTO_A)}
    )
    assert por_asiento.status_code == 200
    assert len(por_asiento.json()) == 6
    assert {item["asiento_codigo"] for item in por_asiento.json()} == {"PLA-A"}

    busqueda = client.get(f"{RUTA}/usuarios", headers=headers, params={"q": "SOCIO"})
    assert busqueda.status_code == 200
    assert [item["email"] for item in busqueda.json()] == ["socio-a-ex26@terralia.es"]

    inactivos = client.get(f"{RUTA}/usuarios", headers=headers, params={"activo": "false"})
    assert inactivos.status_code == 200
    assert inactivos.json() == []

    # Las cuentas de plataforma ya no viven en ``users``: no aparecen en este
    # listado, que es solo de usuarios de estudio.
    plataforma = client.get(f"{RUTA}/usuarios", headers=headers, params={"q": "plataforma-ex26"})
    assert plataforma.status_code == 200
    assert plataforma.json() == []

    por_codigo = client.get(f"{RUTA}/usuarios", headers=headers, params={"q": CODIGO_GESTOR_A})
    assert por_codigo.status_code == 200
    assert [item["id"] for item in por_codigo.json()] == [str(GESTOR_A)]

    por_estudio_b = client.get(
        f"{RUTA}/usuarios", headers=headers, params={"asiento_id": str(ASIENTO_B)}
    )
    assert [item["email"] for item in por_estudio_b.json()] == [EMAIL_GESTOR_B]


def test_patch_usuario_nombre_rol_y_estado(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = client.patch(
        f"{RUTA}/usuarios/{GESTOR_A}",
        headers=headers,
        json={"full_name": "Gestor A actualizado", "role": "delineante", "is_active": False},
    )
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["full_name"] == "Gestor A actualizado"
    assert datos["role"] == "delineante"
    assert datos["is_active"] is False

    with SessionLocal() as db:
        usuario = db.get(User, GESTOR_A)
        assert usuario is not None
        assert usuario.full_name == "Gestor A actualizado"
        assert usuario.role == "delineante"
        assert usuario.is_active is False

    inexistente = client.patch(
        f"{RUTA}/usuarios/00000000-0000-4000-8000-000000000099",
        headers=headers,
        json={"full_name": "Nadie"},
    )
    assert inexistente.status_code == 404
    assert _error(inexistente) == "USUARIO_NO_EXISTE"

    rol_invalido = client.patch(
        f"{RUTA}/usuarios/{GESTOR_A}", headers=headers, json={"role": "superadmin"}
    )
    assert rol_invalido.status_code == 422
    assert _error(rol_invalido) == "ROL_INVALIDO"


# ---------------------------------------------------------------------------
# Contraseñas
# ---------------------------------------------------------------------------


def test_reset_de_password_sin_devolver_secretos(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    with SessionLocal() as db:
        hash_anterior = db.get(User, GESTOR_A).hashed_password

    respuesta = client.post(
        f"{RUTA}/usuarios/{GESTOR_A}/password",
        headers=headers,
        json={"password": "nueva-clave-segura-123"},
    )
    assert respuesta.status_code == 204, respuesta.text
    assert respuesta.text == ""

    with SessionLocal() as db:
        hash_nuevo = db.get(User, GESTOR_A).hashed_password
    assert hash_nuevo != hash_anterior
    assert verify_password("nueva-clave-segura-123", hash_nuevo)
    assert not verify_password(CLAVE, hash_nuevo)

    antiguo = client.post("/api/auth/login", json={"email": EMAIL_GESTOR_A, "password": CLAVE})
    assert antiguo.status_code == 401
    nuevo = client.post(
        "/api/auth/login",
        json={"email": EMAIL_GESTOR_A, "password": "nueva-clave-segura-123"},
    )
    assert nuevo.status_code == 200


def test_password_respeta_12_caracteres_y_72_bytes(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)

    corta = client.post(
        f"{RUTA}/usuarios/{GESTOR_A}/password",
        headers=headers,
        json={"password": "corta-12345"},
    )
    assert corta.status_code == 422

    larga = client.post(
        f"{RUTA}/usuarios/{GESTOR_A}/password",
        headers=headers,
        json={"password": "x" * 73},
    )
    assert larga.status_code == 422

    justa = client.post(
        f"{RUTA}/usuarios/{GESTOR_A}/password",
        headers=headers,
        json={"password": "x" * 72},
    )
    assert justa.status_code == 204


# ---------------------------------------------------------------------------
# Asignación y baja lógica
# ---------------------------------------------------------------------------


def test_asignar_y_reasignar_usuario(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    creado = _crear_usuario(client, headers, ASIENTO_A, email="reasignable-ex26@terralia.es")
    assert creado.status_code == 201
    usuario_id = creado.json()["id"]
    codigo_original = creado.json()["codigo"]
    assert codigo_original.startswith("TER-PLA-A-")

    a_b = client.post(
        f"{RUTA}/usuarios/{usuario_id}/asiento",
        headers=headers,
        json={"asiento_id": str(ASIENTO_B)},
    )
    assert a_b.status_code == 200, a_b.text
    assert a_b.json()["asiento_id"] == str(ASIENTO_B)
    assert a_b.json()["asiento_codigo"] == "PLA-B"
    # El código se regenera con el prefijo del estudio de destino.
    assert a_b.json()["codigo"] != codigo_original
    assert a_b.json()["codigo"].startswith("TER-PLA-B-")

    a_a = client.post(
        f"{RUTA}/usuarios/{usuario_id}/asiento",
        headers=headers,
        json={"asiento_id": str(ASIENTO_A)},
    )
    assert a_a.status_code == 200
    assert a_a.json()["asiento_id"] == str(ASIENTO_A)
    assert a_a.json()["codigo"].startswith("TER-PLA-A-")

    inexistente = client.post(
        f"{RUTA}/usuarios/{usuario_id}/asiento",
        headers=headers,
        json={"asiento_id": "00000000-0000-4000-8000-000000000099"},
    )
    assert inexistente.status_code == 404
    assert _error(inexistente) == "ESTUDIO_NO_EXISTE"

    # Una cuenta de plataforma no puede asignarse a un estudio.
    plataforma = client.post(
        f"{RUTA}/usuarios/{PLATAFORMA}/asiento",
        headers=headers,
        json={"asiento_id": str(ASIENTO_A)},
    )
    assert plataforma.status_code == 409
    assert _error(plataforma) == "CUENTA_PLATAFORMA_NO_ASIGNABLE"


def test_baja_logica_de_usuario(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    creado = _crear_usuario(client, headers, ASIENTO_A, email="baja-ex26@terralia.es")
    usuario_id = creado.json()["id"]

    baja = client.delete(f"{RUTA}/usuarios/{usuario_id}", headers=headers)
    assert baja.status_code == 204
    with SessionLocal() as db:
        usuario = db.get(User, usuario_id)
        assert usuario is not None  # no se borra la fila
        assert usuario.is_active is False

    login = client.post(
        "/api/auth/login",
        json={"email": "baja-ex26@terralia.es", "password": "clave-usuario-123"},
    )
    assert login.status_code == 403

    repetida = client.delete(f"{RUTA}/usuarios/{usuario_id}", headers=headers)
    assert repetida.status_code == 404
    assert _error(repetida) == "USUARIO_NO_EXISTE"


def test_borrado_definitivo_de_usuario_de_estudio(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    creado = _crear_usuario(client, headers, ASIENTO_A, email="borrado-ex26@terralia.es")
    assert creado.status_code == 201, creado.text
    usuario_id = creado.json()["id"]
    codigo = creado.json()["codigo"]

    borrado = client.delete(f"{RUTA}/usuarios/{usuario_id}/definitivo", headers=headers)
    assert borrado.status_code == 204
    assert borrado.text == ""

    with SessionLocal() as db:
        assert db.get(User, usuario_id) is None

    # El código deja de servir y el borrado no se puede repetir.
    login = client.post("/api/auth/login-codigo", json={"codigo": codigo})
    assert login.status_code == 401
    repetido = client.delete(f"{RUTA}/usuarios/{usuario_id}/definitivo", headers=headers)
    assert repetido.status_code == 404
    assert _error(repetido) == "USUARIO_NO_EXISTE"


def test_borrado_definitivo_de_gestor(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    borrado = client.delete(f"{RUTA}/usuarios/{GESTOR_A}/definitivo", headers=headers)
    assert borrado.status_code == 204

    with SessionLocal() as db:
        assert db.get(User, GESTOR_A) is None


def test_borrado_definitivo_protege_ultimo_admin_y_cuenta_propia(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)

    ultimo = client.delete(f"{RUTA}/admins/{PLATAFORMA}/definitivo", headers=headers)
    assert ultimo.status_code == 409
    assert _error(ultimo) == "ULTIMO_ADMIN_PLATAFORMA"

    segundo = client.post(
        f"{RUTA}/admins",
        headers=headers,
        json={
            "email": "borrado-propio-ex26@terralia.es",
            "full_name": "Gestor Borrado Propio",
            "password": "clave-borrado-123",
        },
    )
    assert segundo.status_code == 201, segundo.text
    segundo_id = segundo.json()["id"]

    login = client.post(
        "/api/auth/login",
        json={
            "email": "borrado-propio-ex26@terralia.es",
            "password": "clave-borrado-123",
        },
    )
    assert login.status_code == 200
    headers_segundo = auth(login.json()["access_token"])

    propia = client.delete(f"{RUTA}/admins/{segundo_id}/definitivo", headers=headers_segundo)
    assert propia.status_code == 409
    assert _error(propia) == "NO_PUEDES_BORRARTE"

    # Otro admin sí puede borrarlo.
    borrado = client.delete(f"{RUTA}/admins/{segundo_id}/definitivo", headers=headers)
    assert borrado.status_code == 204
    with SessionLocal() as db:
        assert db.get(PlatformAdmin, segundo_id) is None


# ---------------------------------------------------------------------------
# Estudio inactivo
# ---------------------------------------------------------------------------


def test_estudio_inactivo_bloquea_a_sus_usuarios_y_se_puede_reactivar(client, escenario_plataforma):
    login = client.post(
        "/api/auth/login",
        json={"email": EMAIL_GESTOR_INACTIVO, "password": CLAVE},
    )
    assert login.status_code == 200, login.text
    headers_estudio = auth(login.json()["access_token"])

    for ruta in ("/api/asientos/me", "/api/panel", "/api/oficina/clientes"):
        respuesta = client.get(ruta, headers=headers_estudio)
        assert respuesta.status_code == 403, (ruta, respuesta.text)
        assert _error(respuesta) == "ASIENTO_INACTIVO", ruta

    headers_plataforma = auth(escenario_plataforma.plataforma_token)
    reactivar = client.patch(
        f"{RUTA}/estudios/{ASIENTO_INACTIVO}",
        headers=headers_plataforma,
        json={"activo": True},
    )
    assert reactivar.status_code == 200

    me = client.get("/api/asientos/me", headers=headers_estudio)
    assert me.status_code == 200
    assert me.json()["codigo"] == "PLA-C"


# ---------------------------------------------------------------------------
# Último admin de plataforma y creación de otros admins
# ---------------------------------------------------------------------------


def test_ultimo_admin_de_plataforma_esta_protegido(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)

    baja = client.delete(f"{RUTA}/admins/{PLATAFORMA}", headers=headers)
    assert baja.status_code == 409
    assert _error(baja) == "ULTIMO_ADMIN_PLATAFORMA"

    desactivar = client.patch(
        f"{RUTA}/admins/{PLATAFORMA}", headers=headers, json={"is_active": False}
    )
    assert desactivar.status_code == 409
    assert _error(desactivar) == "ULTIMO_ADMIN_PLATAFORMA"

    # Una cuenta de plataforma no tiene rol de estudio que cambiar.
    rol = client.patch(f"{RUTA}/admins/{PLATAFORMA}", headers=headers, json={"role": "estudio"})
    assert rol.status_code == 422

    with SessionLocal() as db:
        admin = db.get(PlatformAdmin, PLATAFORMA)
        assert admin is not None
        assert admin.is_active is True


def test_crear_segundo_admin_de_plataforma_y_degradar_al_primero(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    creado = client.post(
        f"{RUTA}/admins",
        headers=headers,
        json={
            "email": "segundo-plataforma-ex26@terralia.es",
            "full_name": "Segundo Admin Plataforma",
            "password": "clave-segundo-123",
        },
    )
    assert creado.status_code == 201, creado.text
    assert creado.json()["asiento_id"] is None
    assert creado.json()["asiento_codigo"] is None
    assert creado.json()["role"] == "platform_admin"

    baja = client.delete(f"{RUTA}/admins/{PLATAFORMA}", headers=headers)
    assert baja.status_code == 204

    login = client.post(
        "/api/auth/login",
        json={
            "email": "segundo-plataforma-ex26@terralia.es",
            "password": "clave-segundo-123",
        },
    )
    assert login.status_code == 200
    headers_segundo = auth(login.json()["access_token"])
    estado = client.get(f"{RUTA}/estado", headers=headers_segundo)
    assert estado.status_code == 200

    # El segundo ya es el último: tampoco se puede desactivar.
    ultimo = client.delete(f"{RUTA}/admins/{creado.json()['id']}", headers=headers_segundo)
    assert ultimo.status_code == 409
    assert _error(ultimo) == "ULTIMO_ADMIN_PLATAFORMA"


# ---------------------------------------------------------------------------
# Estado de plataforma
# ---------------------------------------------------------------------------


def test_estado_de_plataforma(client, escenario_plataforma):
    headers = auth(escenario_plataforma.plataforma_token)
    respuesta = client.get(f"{RUTA}/estado", headers=headers)
    assert respuesta.status_code == 200, respuesta.text
    datos = respuesta.json()
    assert datos["ok"] is True
    assert datos["salud"] == "ok"
    assert datos["asientos"] == {"total": 3, "activos": 2}
    assert datos["usuarios"]["total"] == 8
    assert datos["usuarios"]["activos"] == 8
    assert datos["usuarios"]["plataforma"] == 1
    assert datos["ledger"]["ok"] is True
    assert datos["ledger"]["eventos"] == 0
    assert "DATABASE_URL" not in respuesta.text
    assert EMAIL_PLATAFORMA not in respuesta.text
