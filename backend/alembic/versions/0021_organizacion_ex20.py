"""Organización virtual: ciclos, bandeja, estado y uso (EX-20)

Revision ID: 0021_organizacion_ex20
Revises: 0020_evidencias_ex19
Create Date: 2026-10-23

Decisiones del paquete (documentadas en ``docs/HANDOFF_EX-01.md``):

* **Sin Arq ni Redis**: el host no los tiene. El plan se adapta a un runner en
  proceso con la cola y el lock en PostgreSQL. ``org_ciclos`` tiene un índice
  único parcial por asiento para ``estado='en_curso'`` (un ciclo activo) y un
  ``latido`` que permite recuperar un ciclo huérfano a los 30 minutos.
* **``org_patrones`` no se crea**: los patrones se derivan de
  ``org_bandeja`` en cada lectura (misma decisión que el legacy). Persistirlos
  duplicaría la fuente de verdad y se quedarían obsoletos.
* **``org_estado``** (equivalente justificado) guarda por asiento los ajustes
  humanos de cadencia, las últimas ejecuciones por tarea y el historial de
  quién cambió qué. Sin él, el ciclo no puede respetar cadencias ni dejar
  traza del clic humano.
* **Bandeja**: índice único parcial ``(asiento_id, clave_dedupe)`` para
  pendientes. 20 escritores concurrentes no duplican ni pierden propuestas.
* **``org_uso``**: una fila por ciclo (motor/modelo, llamadas, propuestas,
  errores, ms, ok). Nunca guarda claves, URL base, entrada, hechos, texto ni
  propuestas. ``GET /api/ia-uso`` la lee.
* **``origen``** se añade como columna nullable a las seis colecciones
  destino. El legacy lo guardaba en el registro creado al aplicar
  (``organizacion:<dep>``); la alternativa de dejarlo solo en la bandeja
  habría perdido la traza al borrar la propuesta.
* **Retención**: 60 ciclos por asiento y 500 filas de bandeja (conservando
  todas las pendientes). Se aplica en el runner, no con triggers.
* ``terralia_app`` recibe ``SELECT/INSERT/UPDATE/DELETE`` y **no**
  ``TRUNCATE``; el propietario conserva ``TRUNCATE`` para los tests.
* No hay seed de contrato: ``/api/organizacion`` ya resuelve el módulo
  ``organizacion`` de la migración 0004.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0021_organizacion_ex20"
down_revision: str | None = "0020_evidencias_ex19"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TENANT = "terralia_app"
ASIENTO_ACTUAL = "nullif(current_setting('app.asiento', true), '')::uuid"

TABLAS = ("org_ciclos", "org_estado", "org_bandeja", "org_uso")

COLS_ORIGEN = (
    ("encargos", "ck_encargos_origen"),
    ("tareas", "ck_tareas_origen"),
    ("actas", "ck_actas_origen"),
    ("ordenes", "ck_ordenes_origen"),
    ("lecciones", "ck_lecciones_origen"),
    ("licencias", "ck_licencias_origen"),
)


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


def _rls(tabla: str) -> None:
    op.execute(f"ALTER TABLE {tabla} ENABLE ROW LEVEL SECURITY")
    for verbo, sufijo in (
        ("SELECT", "select"),
        ("INSERT", "insert"),
        ("UPDATE", "update"),
        ("DELETE", "delete"),
    ):
        # UPDATE necesita USING y WITH CHECK: sin USING, ``SELECT ... FOR
        # UPDATE`` no ve la fila del asiento y el lock de bandeja devuelve
        # vacío. Es el mismo patrón que la política de ``evidencias`` (0020).
        if verbo == "INSERT":
            clausula = f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
        elif verbo == "UPDATE":
            clausula = (
                f"USING (asiento_id = {ASIENTO_ACTUAL}) "
                f"WITH CHECK (asiento_id = {ASIENTO_ACTUAL})"
            )
        else:
            clausula = f"USING (asiento_id = {ASIENTO_ACTUAL})"
        op.execute(
            f"CREATE POLICY {tabla}_tenant_{sufijo} ON {tabla} FOR {verbo} "
            f"TO {TENANT} {clausula}"
        )
    op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tabla} TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON {tabla} FROM {TENANT}")


def upgrade() -> None:
    _exigir_rol_de_ejecucion()
    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")

    # ------------------------------------------------------------------
    # org_ciclos
    # ------------------------------------------------------------------
    op.create_table(
        "org_ciclos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column(
            "estado", sa.Text(), server_default="en_curso", nullable=False
        ),
        sa.Column(
            "inicio",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("fin", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "latido",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("motor", sa.Text(), nullable=True),
        sa.Column(
            "investigacion",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("llamadas", sa.Integer(), server_default="0", nullable=False),
        sa.Column("propuestas", sa.Integer(), server_default="0", nullable=False),
        sa.Column("errores", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "ok", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "informe",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "estado IN ('en_curso', 'ok', 'error', 'interrumpido')",
            name="ck_org_ciclos_estado",
        ),
        sa.CheckConstraint("llamadas >= 0", name="ck_org_ciclos_llamadas"),
        sa.CheckConstraint("propuestas >= 0", name="ck_org_ciclos_propuestas"),
        sa.CheckConstraint("errores >= 0", name="ck_org_ciclos_errores"),
        sa.CheckConstraint(
            "pg_column_size(informe) <= 1048576", name="ck_org_ciclos_informe"
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_org_ciclos_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_org_ciclos_asiento_inicio",
        "org_ciclos",
        ["asiento_id", "inicio", "id"],
    )
    op.create_index(
        "uq_org_ciclos_en_curso",
        "org_ciclos",
        ["asiento_id"],
        unique=True,
        postgresql_where=sa.text("estado = 'en_curso'"),
    )

    # ------------------------------------------------------------------
    # org_estado
    # ------------------------------------------------------------------
    op.create_table(
        "org_estado",
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column(
            "ajustes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "ultimas",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "historial_cadencia",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "actualizado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "jsonb_typeof(ajustes) = 'object'", name="ck_org_estado_ajustes"
        ),
        sa.CheckConstraint(
            "pg_column_size(ajustes) <= 8192", name="ck_org_estado_ajustes_tamano"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(ultimas) = 'object'", name="ck_org_estado_ultimas"
        ),
        sa.CheckConstraint(
            "pg_column_size(ultimas) <= 131072", name="ck_org_estado_ultimas_tamano"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(historial_cadencia) = 'array'",
            name="ck_org_estado_historial_tipo",
        ),
        sa.CheckConstraint(
            "pg_column_size(historial_cadencia) <= 65536",
            name="ck_org_estado_historial_tamano",
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_org_estado_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("asiento_id"),
    )

    # ------------------------------------------------------------------
    # org_bandeja
    # ------------------------------------------------------------------
    op.create_table(
        "org_bandeja",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("ciclo_id", sa.Uuid(), nullable=True),
        sa.Column("departamento", sa.Text(), nullable=False),
        sa.Column(
            "origen",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("col", sa.Text(), nullable=False),
        sa.Column(
            "item",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("clave_dedupe", sa.Text(), nullable=False),
        sa.Column(
            "estado", sa.Text(), server_default="pendiente", nullable=False
        ),
        sa.Column("registro_id", sa.Uuid(), nullable=True),
        sa.Column("decidido_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decidido_por", sa.Text(), nullable=True),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "estado IN ('pendiente', 'aplicada', 'descartada')",
            name="ck_org_bandeja_estado",
        ),
        sa.CheckConstraint(
            "col IN ('tareas', 'actas', 'ordenes', 'lecciones', 'licencias', 'encargos')",
            name="ck_org_bandeja_col",
        ),
        sa.CheckConstraint(
            "btrim(departamento) <> ''", name="ck_org_bandeja_departamento"
        ),
        sa.CheckConstraint(
            "char_length(clave_dedupe) <= 600", name="ck_org_bandeja_clave"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(origen) = 'object'", name="ck_org_bandeja_origen_tipo"
        ),
        sa.CheckConstraint(
            "pg_column_size(origen) <= 16384", name="ck_org_bandeja_origen_tamano"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(item) = 'object'", name="ck_org_bandeja_item_tipo"
        ),
        sa.CheckConstraint(
            "pg_column_size(item) <= 65536", name="ck_org_bandeja_item_tamano"
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_org_bandeja_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ciclo_id"],
            ["org_ciclos.id"],
            name="fk_org_bandeja_ciclo_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_org_bandeja_asiento_creado",
        "org_bandeja",
        ["asiento_id", "creado_en", "id"],
    )
    op.create_index(
        "ix_org_bandeja_asiento_estado",
        "org_bandeja",
        ["asiento_id", "estado", "creado_en"],
    )
    op.create_index(
        "ix_org_bandeja_ciclo", "org_bandeja", ["asiento_id", "ciclo_id"]
    )
    op.create_index(
        "uq_org_bandeja_pendiente",
        "org_bandeja",
        ["asiento_id", "clave_dedupe"],
        unique=True,
        postgresql_where=sa.text("estado = 'pendiente'"),
    )

    # ------------------------------------------------------------------
    # org_uso
    # ------------------------------------------------------------------
    op.create_table(
        "org_uso",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("ciclo_id", sa.Uuid(), nullable=True),
        sa.Column("motor", sa.Text(), nullable=True),
        sa.Column("llamadas", sa.Integer(), server_default="0", nullable=False),
        sa.Column("propuestas", sa.Integer(), server_default="0", nullable=False),
        sa.Column("errores", sa.Integer(), server_default="0", nullable=False),
        sa.Column("duracion_ms", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "ok", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("llamadas >= 0", name="ck_org_uso_llamadas"),
        sa.CheckConstraint("propuestas >= 0", name="ck_org_uso_propuestas"),
        sa.CheckConstraint("errores >= 0", name="ck_org_uso_errores"),
        sa.CheckConstraint("duracion_ms >= 0", name="ck_org_uso_duracion"),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_org_uso_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["ciclo_id"],
            ["org_ciclos.id"],
            name="fk_org_uso_ciclo_id",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_org_uso_asiento_creado", "org_uso", ["asiento_id", "creado_en", "id"]
    )

    for tabla in TABLAS:
        _rls(tabla)

    # ``origen`` en las colecciones destino: traza de la propuesta aplicada.
    for tabla, _nombre_check in COLS_ORIGEN:
        op.add_column(tabla, sa.Column("origen", sa.Text(), nullable=True))


def downgrade() -> None:
    for tabla, _nombre_check in reversed(COLS_ORIGEN):
        op.execute(f"ALTER TABLE {tabla} DROP COLUMN IF EXISTS origen")

    for tabla in reversed(TABLAS):
        for verbo in ("delete", "update", "insert", "select"):
            op.execute(f"DROP POLICY IF EXISTS {tabla}_tenant_{verbo} ON {tabla}")

    op.drop_index("ix_org_uso_asiento_creado", table_name="org_uso")
    op.drop_table("org_uso")

    op.drop_index("uq_org_bandeja_pendiente", table_name="org_bandeja")
    op.drop_index("ix_org_bandeja_ciclo", table_name="org_bandeja")
    op.drop_index("ix_org_bandeja_asiento_estado", table_name="org_bandeja")
    op.drop_index("ix_org_bandeja_asiento_creado", table_name="org_bandeja")
    op.drop_table("org_bandeja")

    op.drop_table("org_estado")

    op.drop_index("uq_org_ciclos_en_curso", table_name="org_ciclos")
    op.drop_index("ix_org_ciclos_asiento_inicio", table_name="org_ciclos")
    op.drop_table("org_ciclos")
