"""Agentes externos, tokens acotados y traza de uso (EX-21)

Revision ID: 0022_agentes_ex21
Revises: 0021_organizacion_ex20
Create Date: 2026-10-23

Decisiones del paquete (documentadas en ``docs/HANDOFF_EX-01.md``):

* **Autenticación por token, no por sesión.** ``obra_ag_<secreto>``. La fila
  guarda solo ``hash = sha256(sal + ':' + token)`` y la sal; el valor se
  muestra una vez. La verificación se hace con el rol propietario (el token no
  tiene asiento hasta resolverse) y la comparación es en tiempo constante. La
  revocación es inmediata: la fila revocada no se considera en cada llamada.
* **RLS por asiento** en ``agentes`` y ``agentes_uso``. ``terralia_app`` recibe
  ``SELECT/INSERT/UPDATE/DELETE`` y **no** ``TRUNCATE``.
* **``agentes_uso``** es la traza por llamada (GET y POST) con la identidad del
  agente. Se justifica frente a ``ia_uso`` porque el ledger solo admite
  ``intent``/``result`` de métodos mutantes y aquí hay que cubrir también los
  GET; además la tabla conserva ``vista``/``skill``/``llm``/``propuestas`` sin
  mezclar el uso humano con el de los bots. Nunca guarda token, hash, sal,
  cuerpo, hechos ni texto.
* **Contrato**: se añade el módulo ``agentes`` con orden 14, **antes** de
  ``plataforma`` (que pasa a 15). Así ``/api/agentes/*`` se audita como
  ``agentes`` y no como ``plataforma``. ``gate_humano_borrado=false`` y
  ``autonomia=1``: el agente propone, nunca aplica ni borra.
* **Retención**: los agentes revocados se conservan para auditoría y se podan
  desde el CLI a los 365 días; ``agentes_uso`` se poda a las 5.000 filas más
  recientes por asiento. No hay triggers ni workers nuevos.
* **Sin ``ia_uso.agente_id``** y **sin ampliar ``org_bandeja``** a capítulos de
  mesa: la bandeja mantiene sus seis colecciones de oficina (decisión de
  exclusión documentada). Los capítulos de ``skill-mesa`` no se encolan.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0022_agentes_ex21"
down_revision: str | None = "0021_organizacion_ex20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TENANT = "terralia_app"
TABLA_CONTRATO = "modulos_contrato"
TABLAS = ("agentes", "agentes_uso")

MODULO = {
    "id": "agentes",
    "version": "1.0.0",
    "orden": 14,
    "prefijos_ruta": ["/api/agentes"],
    "autonomia": 1,
    "permite": [
        "leer estado y catálogo del agente (sin secretos)",
        "ejecutar skills acotadas por ámbito y rol",
        "proponer registros a la bandeja (nunca aplicar)",
        "leer organización, proyectos, CAD y FreeCAD del asiento",
        "consulta normativa con citas (UrbaLex)",
    ],
    "gate_humano_borrado": False,
}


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
        if verbo == "INSERT":
            clausula = "WITH CHECK (asiento_id = nullif(current_setting('app.asiento', true), '')::uuid)"
        elif verbo == "UPDATE":
            clausula = (
                "USING (asiento_id = nullif(current_setting('app.asiento', true), '')::uuid) "
                "WITH CHECK (asiento_id = nullif(current_setting('app.asiento', true), '')::uuid)"
            )
        else:
            clausula = "USING (asiento_id = nullif(current_setting('app.asiento', true), '')::uuid)"
        op.execute(
            f"CREATE POLICY {tabla}_tenant_{sufijo} ON {tabla} FOR {verbo} "
            f"TO {TENANT} {clausula}"
        )
    op.execute(f"REVOKE ALL PRIVILEGES ON {tabla} FROM PUBLIC")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tabla} TO {TENANT}")
    op.execute(f"REVOKE TRUNCATE ON {tabla} FROM {TENANT}")


def _sembrar_contrato() -> None:
    bind = op.get_bind()
    orden_plataforma = bind.execute(
        sa.text(f"SELECT orden FROM {TABLA_CONTRATO} WHERE id = 'plataforma'")
    ).scalar()
    if orden_plataforma is None:
        raise RuntimeError(
            "No existe el módulo 'plataforma' en modulos_contrato; "
            "aplica primero la migración 0004."
        )
    if orden_plataforma == 14:
        bind.execute(
            sa.text(
                f"UPDATE {TABLA_CONTRATO} SET orden = 15 WHERE id = 'plataforma'"
            )
        )
    elif orden_plataforma != 15:
        raise RuntimeError(
            "El orden de 'plataforma' no es el esperado (14 o 15); "
            "revisa modulos_contrato antes de aplicar 0022."
        )

    bind.execute(
        sa.text(
            f"""
            INSERT INTO {TABLA_CONTRATO} (
                id, version, orden, prefijos_ruta, autonomia, permite,
                gate_humano_borrado
            )
            VALUES (
                :id, :version, :orden, CAST(:prefijos_ruta AS jsonb), :autonomia,
                CAST(:permite AS jsonb), :gate_humano_borrado
            )
            ON CONFLICT (id) DO UPDATE SET
                version = EXCLUDED.version,
                orden = EXCLUDED.orden,
                prefijos_ruta = EXCLUDED.prefijos_ruta,
                autonomia = EXCLUDED.autonomia,
                permite = EXCLUDED.permite,
                gate_humano_borrado = EXCLUDED.gate_humano_borrado
            """
        ),
        {
            "id": MODULO["id"],
            "version": MODULO["version"],
            "orden": MODULO["orden"],
            "prefijos_ruta": json.dumps(MODULO["prefijos_ruta"]),
            "autonomia": MODULO["autonomia"],
            "permite": json.dumps(MODULO["permite"], ensure_ascii=False),
            "gate_humano_borrado": MODULO["gate_humano_borrado"],
        },
    )


def upgrade() -> None:
    _exigir_rol_de_ejecucion()
    op.execute(f"GRANT USAGE ON SCHEMA public TO {TENANT}")

    op.create_table(
        "agentes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column(
            "ambitos",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("seccion", sa.Text(), nullable=True),
        sa.Column("sal", sa.Text(), nullable=False),
        sa.Column("hash", sa.Text(), nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("ultimo_uso", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "revocado", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("revocado_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("btrim(nombre) <> ''", name="ck_agentes_nombre"),
        sa.CheckConstraint(
            "char_length(nombre) <= 60", name="ck_agentes_nombre_largo"
        ),
        sa.CheckConstraint(
            "seccion IS NULL OR char_length(seccion) <= 60", name="ck_agentes_seccion"
        ),
        sa.CheckConstraint(
            "jsonb_typeof(ambitos) = 'array'", name="ck_agentes_ambitos_tipo"
        ),
        sa.CheckConstraint(
            "jsonb_array_length(ambitos) BETWEEN 1 AND 30",
            name="ck_agentes_ambitos_cantidad",
        ),
        sa.CheckConstraint(
            "pg_column_size(ambitos) <= 8192", name="ck_agentes_ambitos_tamano"
        ),
        sa.CheckConstraint("sal ~ '^[0-9a-f]{16,128}$'", name="ck_agentes_sal"),
        sa.CheckConstraint("hash ~ '^[0-9a-f]{64}$'", name="ck_agentes_hash"),
        sa.CheckConstraint(
            "(revocado = false AND revocado_en IS NULL) "
            "OR (revocado = true AND revocado_en IS NOT NULL)",
            name="ck_agentes_revocado",
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_agentes_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agentes_asiento_creado", "agentes", ["asiento_id", "creado_en", "id"]
    )
    op.create_index(
        "ix_agentes_asiento_revocado",
        "agentes",
        ["asiento_id", "revocado", "creado_en"],
    )

    op.create_table(
        "agentes_uso",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asiento_id", sa.Uuid(), nullable=False),
        sa.Column("agente_id", sa.Uuid(), nullable=False),
        sa.Column("metodo", sa.Text(), nullable=False),
        sa.Column("ruta", sa.Text(), nullable=False),
        sa.Column("estado", sa.Integer(), nullable=False),
        sa.Column(
            "ok", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "duracion_ms", sa.Integer(), server_default="0", nullable=False
        ),
        sa.Column("vista", sa.Text(), nullable=True),
        sa.Column("skill", sa.Text(), nullable=True),
        sa.Column(
            "llm", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("propuestas", sa.Integer(), server_default="0", nullable=False),
        sa.Column("descartados", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "creado_en",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("metodo IN ('GET', 'POST')", name="ck_agentes_uso_metodo"),
        sa.CheckConstraint("char_length(ruta) <= 200", name="ck_agentes_uso_ruta"),
        sa.CheckConstraint(
            "estado BETWEEN 100 AND 599", name="ck_agentes_uso_estado"
        ),
        sa.CheckConstraint("duracion_ms >= 0", name="ck_agentes_uso_duracion"),
        sa.CheckConstraint("propuestas >= 0", name="ck_agentes_uso_propuestas"),
        sa.CheckConstraint("descartados >= 0", name="ck_agentes_uso_descartados"),
        sa.CheckConstraint(
            "vista IS NULL OR char_length(vista) <= 80", name="ck_agentes_uso_vista"
        ),
        sa.CheckConstraint(
            "skill IS NULL OR char_length(skill) <= 120", name="ck_agentes_uso_skill"
        ),
        sa.CheckConstraint(
            "error IS NULL OR char_length(error) <= 80", name="ck_agentes_uso_error"
        ),
        sa.ForeignKeyConstraint(
            ["asiento_id"],
            ["asientos.id"],
            name="fk_agentes_uso_asiento_id",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_agentes_uso_asiento_creado",
        "agentes_uso",
        ["asiento_id", "creado_en", "id"],
    )
    op.create_index(
        "ix_agentes_uso_asiento_agente",
        "agentes_uso",
        ["asiento_id", "agente_id", "creado_en"],
    )

    for tabla in TABLAS:
        _rls(tabla)

    _sembrar_contrato()


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text(f"DELETE FROM {TABLA_CONTRATO} WHERE id = 'agentes'"))
    bind.execute(
        sa.text(
            f"UPDATE {TABLA_CONTRATO} SET orden = 14 "
            "WHERE id = 'plataforma' AND orden = 15"
        )
    )

    for tabla in reversed(TABLAS):
        for verbo in ("delete", "update", "insert", "select"):
            op.execute(f"DROP POLICY IF EXISTS {tabla}_tenant_{verbo} ON {tabla}")

    op.drop_index("ix_agentes_uso_asiento_agente", table_name="agentes_uso")
    op.drop_index("ix_agentes_uso_asiento_creado", table_name="agentes_uso")
    op.drop_table("agentes_uso")

    op.drop_index("ix_agentes_asiento_revocado", table_name="agentes")
    op.drop_index("ix_agentes_asiento_creado", table_name="agentes")
    op.drop_table("agentes")
