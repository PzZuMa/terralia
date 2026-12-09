"""oficina EX-06: tareas, calendario, backlog, lecciones, peritaciones y apuntes

Revision ID: 0008_oficina_ex06
Revises: 0007_contrato_oficina_ex05
Create Date: 2026-10-22

* Cuatro colecciones de negocio con la misma disciplina que EX-04/EX-05:
  UUID, FK a ``asientos``, RLS por asiento, ``expediente_id`` como referencia
  lógica (sin FK; la validación cruzada se hace al escribir), fechas ``DATE``,
  textos ``TEXT`` e ``importe`` ``NUMERIC(14, 2)``.
* ``tareas`` conserva el booleano antiguo ``hecha`` (compatibilidad con los
  datos históricos) y ``estado`` nullable como campo canónico; la lectura
  normaliza ``estado or (hecha ? 'hecha' : 'pendiente')``.
* ``backlog`` guarda una fila por ítem (``titulo``, ``prioridad``, ``estado``,
  ``pedido_por``, ``t``). El máximo de 12 ítems es regla de servicio, no
  constraint: el legacy lo comprobaba al escribir.
* ``calendario`` es un registro **global de claves por asiento**: la ruta ICS
  no tiene sesión y debe resolver la clave antes de fijar el asiento. Como
  ``modulos_contrato``, no lleva RLS y ``terralia_app`` solo recibe SELECT
  (INSERT/UPDATE/DELETE/TRUNCATE revocados); las claves se gestionan por
  seed/SQL, porque el legacy no tenía rutas de alta ni revocación.
* ``terralia_app`` recibe SELECT/INSERT/UPDATE/DELETE (sin TRUNCATE) en las
  cinco tablas de negocio; la migración verifica que el rol existe, no es
  superusuario, no tiene BYPASSRLS y es miembro de ``terralia_user``.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_oficina_ex06"
down_revision: Union[str, None] = "0007_contrato_oficina_ex05"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "terralia_app"
ASIENTO_ACTUAL = "nullif(current_setting('app.asiento', true), '')::uuid"
TABLAS_NEGOCIO = ("tareas", "lecciones", "peritaciones", "apuntes", "backlog")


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


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "actualizado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    ]


def _asiento_fk(nombre: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["asiento_id"], ["asientos.id"], name=nombre, ondelete="RESTRICT"
    )


def _tabla_base(nombre: str, columnas: list[sa.Column], constraints: list) -> None:
    op.create_table(
        nombre,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        *columnas,
        *_timestamps(),
        *constraints,
        _asiento_fk(f"fk_{nombre}_asiento_id"),
        sa.PrimaryKeyConstraint("id"),
    )


def _indices_coleccion(tabla: str) -> None:
    op.create_index(
        f"ix_{tabla}_asiento_creado", tabla, ["asiento_id", "creado_en", "id"]
    )
    op.create_index(
        f"ix_{tabla}_asiento_expediente", tabla, ["asiento_id", "expediente_id"]
    )


def _aplicar_rls(tabla: str) -> None:
    op.execute(f"ALTER TABLE {tabla} ENABLE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabla}_tenant_select ON {tabla} FOR SELECT TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY {tabla}_tenant_insert ON {tabla} FOR INSERT TO {TENANT} "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY {tabla}_tenant_update ON {tabla} FOR UPDATE TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL}) "
        f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
    )
    op.execute(
        f"CREATE POLICY {tabla}_tenant_delete ON {tabla} FOR DELETE TO {TENANT} "
        f"USING (asiento_id = {ASIENTO_ACTUAL})"
    )

    op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tabla} TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON {tabla} FROM {TENANT}")


def upgrade() -> None:
    _exigir_rol_de_ejecucion()

    _tabla_base(
        "tareas",
        [
            sa.Column("titulo", sa.Text(), nullable=False),
            sa.Column("vence", sa.Date(), nullable=True),
            sa.Column("expediente_id", sa.Uuid(), nullable=True),
            sa.Column("estado", sa.Text(), nullable=True),
            sa.Column("notas", sa.Text(), nullable=True),
            sa.Column(
                "hecha", sa.Boolean(), server_default=sa.text("false"), nullable=False
            ),
        ],
        [sa.CheckConstraint("btrim(titulo) <> ''", name="ck_tareas_titulo")],
    )
    _indices_coleccion("tareas")

    _tabla_base(
        "lecciones",
        [
            sa.Column("fecha", sa.Date(), nullable=False),
            sa.Column("ambito", sa.Text(), nullable=True),
            sa.Column("titulo", sa.Text(), nullable=False),
            sa.Column("detalle", sa.Text(), nullable=False),
            sa.Column("expediente_id", sa.Uuid(), nullable=True),
            sa.Column(
                "aplicada", sa.Boolean(), server_default=sa.text("false"), nullable=False
            ),
        ],
        [
            sa.CheckConstraint("btrim(titulo) <> ''", name="ck_lecciones_titulo"),
            sa.CheckConstraint("btrim(detalle) <> ''", name="ck_lecciones_detalle"),
        ],
    )
    _indices_coleccion("lecciones")

    _tabla_base(
        "peritaciones",
        [
            sa.Column("fecha", sa.Date(), nullable=False),
            sa.Column("tipo", sa.Text(), nullable=True),
            sa.Column("cliente", sa.Text(), nullable=True),
            sa.Column("expediente_id", sa.Uuid(), nullable=True),
            sa.Column("elemento", sa.Text(), nullable=True),
            sa.Column("hipotesis", sa.Text(), nullable=True),
            sa.Column("hallazgos", sa.Text(), nullable=True),
            sa.Column("causa", sa.Text(), nullable=True),
            sa.Column("estado", sa.Text(), nullable=True),
        ],
        [],
    )
    _indices_coleccion("peritaciones")

    _tabla_base(
        "apuntes",
        [
            sa.Column("fecha", sa.Date(), nullable=False),
            sa.Column("tipo", sa.Text(), nullable=False),
            sa.Column("categoria", sa.Text(), nullable=True),
            sa.Column("concepto", sa.Text(), nullable=False),
            sa.Column("importe", sa.Numeric(precision=14, scale=2), nullable=False),
            sa.Column("expediente_id", sa.Uuid(), nullable=True),
        ],
        [
            sa.CheckConstraint("btrim(tipo) <> ''", name="ck_apuntes_tipo"),
            sa.CheckConstraint("btrim(concepto) <> ''", name="ck_apuntes_concepto"),
        ],
    )
    _indices_coleccion("apuntes")

    _tabla_base(
        "backlog",
        [
            sa.Column("titulo", sa.Text(), nullable=False),
            sa.Column(
                "prioridad",
                sa.Text(),
                server_default="media",
                nullable=False,
            ),
            sa.Column(
                "estado",
                sa.Text(),
                server_default="pendiente",
                nullable=False,
            ),
            sa.Column("pedido_por", sa.Text(), nullable=True),
            sa.Column(
                "t",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        ],
        [],
    )
    op.create_index("ix_backlog_asiento_t", "backlog", ["asiento_id", "t", "id"])

    op.create_table(
        "calendario",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("clave", sa.Text(), nullable=False),
        sa.Column(
            "revocada", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        *_timestamps(),
        _asiento_fk("fk_calendario_asiento_id"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clave", name="uq_calendario_clave"),
    )
    op.create_index("ix_calendario_asiento", "calendario", ["asiento_id"])

    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")
    for tabla in TABLAS_NEGOCIO:
        _aplicar_rls(tabla)

    # Dato global de claves: sin RLS, solo lectura para el rol de ejecución.
    op.execute("REVOKE ALL PRIVILEGES ON calendario FROM PUBLIC")
    op.execute(f"REVOKE ALL PRIVILEGES ON calendario FROM {TENANT}")
    op.execute(f"GRANT SELECT ON calendario TO {TENANT}")
    op.execute(f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON calendario FROM {TENANT}")


def downgrade() -> None:
    op.execute(f"REVOKE ALL PRIVILEGES ON calendario FROM {TENANT}")
    op.drop_index("ix_calendario_asiento", table_name="calendario")
    op.drop_table("calendario")
    for tabla in reversed(TABLAS_NEGOCIO):
        op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM {TENANT}")
        op.drop_table(tabla)
