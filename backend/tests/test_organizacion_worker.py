"""Runner DB-backed de la organización (EX-20).

No hay Arq ni Redis en el host: la decisión del paquete es un runner en
proceso con el lock y la cola en PostgreSQL. Estas pruebas fijan lo que la
decisión debe garantizar: un ciclo por asiento, dos asientos en paralelo sin
mezclarse, recuperación de un ciclo huérfano por liveness (30 min) y las
retenciones (60 ciclos, 500 propuestas).
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from organizacion_soporte import ASIENTO_A, ASIENTO_B


@contextmanager
def sesion(asiento_id):
    from app.database.base import SessionLocal
    from app.database.rls import apply_tenant_context

    db = SessionLocal()
    try:
        apply_tenant_context(db, asiento_id)
        yield db
    finally:
        db.close()


def _runner():
    from app.services.organizacion import runner

    return runner


def _usuario(db, user_id):
    from app.models.user import User

    return db.get(User, user_id)


def test_dos_asientos_en_paralelo_sin_mezclar_datos(
    escenario_org, sin_grok
):
    from sqlalchemy import select

    from app.models import organizacion_ex20
    from app.models.user import User

    with sesion(ASIENTO_B) as db:
        b_gestor = db.scalar(select(User).where(User.asiento_id == ASIENTO_B))

    def correr(asiento_id, user_id):
        with sesion(asiento_id) as db:
            return _runner().ejecutar_ciclo_sincrono(
                db, asiento_id, _usuario(db, user_id), forzar=True
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(correr, ASIENTO_A, escenario_org.a_gestor_id)
        b = pool.submit(correr, ASIENTO_B, b_gestor.id)
        informe_a = a.result()
        informe_b = b.result()

    assert informe_a["id"] != informe_b["id"]
    assert len(informe_a["departamentos"]) == 10
    assert len(informe_b["departamentos"]) == 10

    with sesion(ASIENTO_A) as db:
        filas = db.scalars(select(organizacion_ex20.OrgCiclo)).all()
        assert {fila.asiento_id for fila in filas} == {ASIENTO_A}
        propuestas = db.scalars(select(organizacion_ex20.OrgBandeja)).all()
        assert all(fila.asiento_id == ASIENTO_A for fila in propuestas)
        assert all(
            "Llamar a la propiedad" != (fila.item or {}).get("titulo")
            for fila in propuestas
        )

    with sesion(ASIENTO_B) as db:
        filas = db.scalars(select(organizacion_ex20.OrgCiclo)).all()
        assert {fila.asiento_id for fila in filas} == {ASIENTO_B}


def test_recupera_ciclo_huerfano_por_liveness(escenario_org, sin_grok):
    from app.models import organizacion_ex20

    viejo = uuid.uuid4()
    with sesion(ASIENTO_A) as db:
        db.add(
            organizacion_ex20.OrgCiclo(
                id=viejo,
                asiento_id=ASIENTO_A,
                estado="en_curso",
                inicio=datetime.now(UTC) - timedelta(minutes=45),
                latido=datetime.now(UTC) - timedelta(minutes=31),
            )
        )
        db.commit()

    with sesion(ASIENTO_A) as db:
        nuevo = _runner().preparar_ciclo(
            db,
            ASIENTO_A,
            _usuario(db, escenario_org.a_gestor_id),
            forzar=True,
            departamento=None,
        )
        viejo_fila = db.get(organizacion_ex20.OrgCiclo, viejo)
        assert viejo_fila.estado == "interrumpido"
        assert viejo_fila.fin is not None
        assert nuevo != viejo
        assert db.get(organizacion_ex20.OrgCiclo, nuevo).estado == "en_curso"
        _runner().cancelar_ciclo(db, ASIENTO_A, nuevo)


def test_un_ciclo_vigente_no_se_recupera(escenario_org, sin_grok):
    from app.core.errores import ErrorApi
    from app.models import organizacion_ex20

    with sesion(ASIENTO_A) as db:
        primero = _runner().preparar_ciclo(
            db,
            ASIENTO_A,
            _usuario(db, escenario_org.a_gestor_id),
            forzar=True,
            departamento=None,
        )
        try:
            _runner().preparar_ciclo(
                db,
                ASIENTO_A,
                _usuario(db, escenario_org.a_gestor_id),
                forzar=True,
                departamento=None,
            )
        except ErrorApi as error:
            assert error.status_code == 409
            assert error.codigo == "CICLO_EN_CURSO"
        else:  # pragma: no cover - el contrato exige el 409
            raise AssertionError("se permitió un segundo ciclo")
        assert db.get(organizacion_ex20.OrgCiclo, primero).estado == "en_curso"
        _runner().cancelar_ciclo(db, ASIENTO_A, primero)


def test_retencion_de_sesenta_ciclos(escenario_org, sin_grok):
    from sqlalchemy import func, select

    from app.models import organizacion_ex20

    base = datetime.now(UTC) - timedelta(days=65)
    with sesion(ASIENTO_A) as db:
        for indice in range(65):
            db.add(
                organizacion_ex20.OrgCiclo(
                    id=uuid.uuid4(),
                    asiento_id=ASIENTO_A,
                    estado="ok",
                    inicio=base + timedelta(days=indice),
                    fin=base + timedelta(days=indice, minutes=1),
                    latido=base + timedelta(days=indice, minutes=1),
                )
            )
        db.commit()
        _runner().podar_ciclos(db, ASIENTO_A)
        total = db.scalar(select(func.count()).select_from(organizacion_ex20.OrgCiclo))
        assert total == 60


def test_retencion_de_quinientas_propuestas_conserva_pendientes(
    escenario_org, sin_grok
):
    from sqlalchemy import func, select

    from app.models import organizacion_ex20

    ahora = datetime.now(UTC)
    with sesion(ASIENTO_A) as db:
        for indice in range(600):
            estado = "pendiente" if indice < 100 else "aplicada"
            db.add(
                organizacion_ex20.OrgBandeja(
                    id=uuid.uuid4(),
                    asiento_id=ASIENTO_A,
                    departamento="dir",
                    origen={"vista": "Panel", "skill": "parte-dia"},
                    col="tareas",
                    item={"titulo": f"fila-{indice}"},
                    clave_dedupe=f"fila-{indice}",
                    estado=estado,
                    decidido_en=None if estado == "pendiente" else ahora,
                    creado_en=ahora - timedelta(minutes=600 - indice),
                )
            )
        db.commit()
        _runner().podar_bandeja(db, ASIENTO_A)
        total = db.scalar(select(func.count()).select_from(organizacion_ex20.OrgBandeja))
        pendientes = db.scalar(
            select(func.count())
            .select_from(organizacion_ex20.OrgBandeja)
            .where(organizacion_ex20.OrgBandeja.estado == "pendiente")
        )
        assert total == 500
        assert pendientes == 100
