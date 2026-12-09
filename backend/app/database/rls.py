"""Contexto de asiento por petición para las políticas RLS.

La aplicación conecta como el rol propietario (``terralia_user``), que se salta
RLS y solo se usa para autenticar y para las operaciones de plataforma. Cada
petición con asiento cambia a ``terralia_app`` (sin LOGIN, sin BYPASSRLS) y fija
``app.asiento``; desde ese momento PostgreSQL filtra todas las filas.

El cambio de rol y el GUC son ``LOCAL`` a la transacción. El listener
``after_begin`` los vuelve a aplicar si una ruta hace commit y abre otra
transacción, para que un commit intermedio no devuelva la sesión al rol
propietario.
"""

import uuid

from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

RUNTIME_ROLE = "terralia_app"


def _apply(connection: Connection, asiento_id: str) -> None:
    # El nombre del rol es una constante del módulo, nunca entrada de usuario.
    connection.exec_driver_sql(f"SET LOCAL ROLE {RUNTIME_ROLE}")
    connection.execute(
        text("SELECT set_config('app.asiento', :asiento, true)"),
        {"asiento": asiento_id},
    )


@event.listens_for(Session, "after_begin")
def _reapply_context(session: Session, transaction, connection: Connection) -> None:
    asiento_id = session.info.get("asiento_id")
    if asiento_id:
        _apply(connection, asiento_id)


def apply_tenant_context(db: Session, asiento_id: uuid.UUID) -> None:
    """Activa RLS para el asiento dado en la sesión de la petición."""
    tenant = str(asiento_id)
    db.info["asiento_id"] = tenant
    # La transacción de autenticación puede estar ya abierta y sin contexto.
    _apply(db.connection(), tenant)
