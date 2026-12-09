"""ledger de auditoría append-only (GD5 fail-closed)

Revision ID: 0003_auditoria_ledger
Revises: 0002_asientos_rls
Create Date: 2026-10-21

El ledger es **global** (no lleva RLS por asiento): encadena toda mutación de
la plataforma. La cadena se cierra con:

* ``event_hash`` único y ``prev_hash`` único: dos eventos no pueden compartir
  predecesor, así que no hay bifurcaciones; solo el primero usa ``GENESIS``.
* Un advisory lock transaccional en el servicio de escritura serializa la
  lectura de la cabeza y el append, de modo que dos peticiones concurrentes no
  leen el mismo ``prev_hash``.
* El rol de ejecución ``terralia_app`` recibe solo SELECT/INSERT. UPDATE,
  DELETE y TRUNCATE quedan revocados tanto para él como para el propietario
  (que puede volver a concedérselos: ver límite de confianza en el servicio).
* Un trigger frena UPDATE/DELETE/TRUNCATE incluso cuando el privilegio se
  recupera. Desactivarlo exige ser propietario (DDL); la cadena sigue
  delatando cualquier reescritura con ``roto_en``.

La migración exige el mismo rol de ejecución que 0002: debe existir, no ser
superusuario, no tener BYPASSRLS y ser miembro de ``terralia_user``.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_auditoria_ledger"
down_revision: Union[str, None] = "0002_asientos_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "terralia_app"
TABLA = "auditoria_eventos"
TRIGGER = "trg_auditoria_append_only"


def _exigir_rol_de_ejecucion() -> None:
    bind = op.get_bind()
    rol = bind.execute(
        sa.text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :rol"),
        {"rol": TENANT},
    ).one_or_none()
    if rol is None:
        raise RuntimeError(
            f"Falta el rol {TENANT}. Ejecuta el paso 2 de README-OPS antes de migrar."
        )
    if rol[0] or rol[1]:
        raise RuntimeError(
            f"{TENANT} es superusuario o tiene BYPASSRLS: anularía el aislamiento. "
            "Recréalo con NOSUPERUSER NOBYPASSRLS."
        )
    miembro = bind.execute(
        sa.text("SELECT pg_has_role('terralia_user', :rol, 'member')"),
        {"rol": TENANT},
    ).scalar()
    if not miembro:
        raise RuntimeError(
            "terralia_user debe ser miembro de terralia_app "
            "(GRANT terralia_app TO terralia_user; ver README-OPS paso 2)."
        )


def upgrade() -> None:
    _exigir_rol_de_ejecucion()

    op.create_table(
        TABLA,
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "ts",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("evento", sa.String(length=10), nullable=False),
        sa.Column("metodo", sa.String(length=10), nullable=False),
        sa.Column("ruta", sa.Text(), nullable=False),
        sa.Column("estado", sa.SmallInteger(), nullable=True),
        sa.Column("asiento_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("modulo", sa.String(length=64), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("prev_hash", sa.Text(), nullable=False),
        sa.Column("event_hash", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "evento IN ('intent', 'result')", name="ck_auditoria_evento"
        ),
        sa.CheckConstraint(
            "metodo IN ('POST', 'PUT', 'PATCH', 'DELETE')",
            name="ck_auditoria_metodo",
        ),
        sa.CheckConstraint(
            "estado IS NULL OR (estado >= 100 AND estado <= 599)",
            name="ck_auditoria_estado",
        ),
        sa.CheckConstraint(
            "event_hash ~ '^[0-9a-f]{64}$'", name="ck_auditoria_event_hash"
        ),
        sa.CheckConstraint(
            "prev_hash = 'GENESIS' OR prev_hash ~ '^[0-9a-f]{64}$'",
            name="ck_auditoria_prev_hash",
        ),
        sa.PrimaryKeyConstraint("seq"),
        sa.UniqueConstraint("event_hash", name="uq_auditoria_event_hash"),
        sa.UniqueConstraint("prev_hash", name="uq_auditoria_prev_hash"),
    )
    op.create_index(
        op.f("ix_auditoria_eventos_request_id"),
        TABLA,
        ["request_id"],
        unique=False,
    )

    op.execute(
        f"""
        CREATE FUNCTION auditoria_eventos_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION
                'auditoria_eventos es append-only: % no permitido', TG_OP;
        END;
        $$
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER {TRIGGER}
        BEFORE UPDATE OR DELETE OR TRUNCATE ON {TABLA}
        FOR EACH STATEMENT EXECUTE FUNCTION auditoria_eventos_append_only()
        """
    )

    op.execute(f"REVOKE ALL PRIVILEGES ON {TABLA} FROM PUBLIC")
    op.execute(f"REVOKE ALL PRIVILEGES ON {TABLA} FROM {TENANT}")
    op.execute(f"GRANT SELECT, INSERT ON {TABLA} TO {TENANT}")
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON {TABLA} FROM {TENANT}")
    # El propietario también pierde UPDATE/DELETE: la app no los necesita y el
    # trigger cubre el caso de que se los vuelva a conceder.
    op.execute(f"REVOKE UPDATE, DELETE ON {TABLA} FROM terralia_user")
    op.execute(
        f"""
        DO $$
        DECLARE secuencia text;
        BEGIN
            secuencia := pg_get_serial_sequence('{TABLA}', 'seq');
            IF secuencia IS NOT NULL THEN
                EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE %s TO {TENANT}', secuencia);
            END IF;
        END;
        $$
        """
    )


def downgrade() -> None:
    op.execute(f"DROP TRIGGER IF EXISTS {TRIGGER} ON {TABLA}")
    op.execute("DROP FUNCTION IF EXISTS auditoria_eventos_append_only()")
    op.drop_index(op.f("ix_auditoria_eventos_request_id"), table_name=TABLA)
    op.drop_table(TABLA)
