"""contratos por módulo y gate humano de borrados (GD6)

Revision ID: 0004_modulos_contrato
Revises: 0003_auditoria_ledger
Create Date: 2026-10-21

La tabla ``modulos_contrato`` es un dato **global de plataforma**, no de
asiento: no lleva RLS y ``terralia_app`` solo recibe SELECT. INSERT, UPDATE,
DELETE y TRUNCATE quedan revocados; el propietario conserva la administración
porque el seed lo aplica esta migración.

El seed es la lista de contratos sancionada por el plan de exportación. Se
transcribe como dato (id, versión, orden, prefijos, autonomía, permisos y flag
de gate), respetando el orden de declaración y con ``plataforma`` al final como
comodín ``/api``. Los metadatos globales del documento de referencia (marco,
regla, nota) no se modelan: son comentarios de contrato, no filas.

El seed es idempotente: elimina filas que no pertenecen al contrato y hace
upsert de las 14 declaradas. La migración exige el mismo rol de ejecución que
0002/0003 (existe, no es superusuario, no tiene BYPASSRLS y es miembro de
``terralia_user``).
"""

import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_modulos_contrato"
down_revision: Union[str, None] = "0003_auditoria_ledger"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT = "terralia_app"
TABLA = "modulos_contrato"

# (id, version, prefijos_ruta, autonomia, permite, gate_humano_borrado)
SEED_MODULOS = (
    (
        "oficina",
        "1.1.0",
        ["/api/oficina", "/api/horas"],
        2,
        [
            "listar",
            "crear",
            "editar",
            "borrar(con gate humano)",
            "trazas",
            "imputar y borrar horas (gate humano)",
        ],
        True,
    ),
    (
        "mesa_obra",
        "1.1.0",
        ["/api/proyectos", "/api/planos"],
        2,
        [
            "crear/guardar/leer proyecto",
            "subir planos",
            "borrar proyecto(con gate humano)",
        ],
        True,
    ),
    (
        "economia",
        "1.1.0",
        ["/api/economia"],
        2,
        ["honorarios y economía"],
        True,
    ),
    (
        "urbaLex",
        "1.1.0",
        ["/api/urbalex", "/api/evidencias"],
        1,
        ["consulta normativa", "evidencias: registrar/borrar(con gate humano)"],
        True,
    ),
    (
        "asistente",
        "1.1.0",
        ["/api/chat"],
        1,
        ["proponer respuestas (clave solo en servidor)"],
        False,
    ),
    (
        "organizacion",
        "1.0.0",
        ["/api/organizacion"],
        1,
        [
            "ciclos de departamentos-agente (Grok)",
            "investigación web/X con fuentes",
            "bandeja: proponer; aplicar/descartar SOLO por decisión humana",
        ],
        False,
    ),
    (
        "copiloto_ia",
        "1.0.0",
        ["/api/ia/skill", "/api/ia/skills"],
        1,
        [
            "ejecutar skills por pestaña (hechos deterministas + redacción LLM)",
            "proponer registros (no escribe: el usuario aplica)",
        ],
        False,
    ),
    (
        "cad",
        "1.0.0",
        ["/api/cad"],
        2,
        [
            "subir DXF/DWG y extraer geometría (ezdxf)",
            "modelo 3D, volúmenes y planos (FreeCAD en obra-cad)",
        ],
        False,
    ),
    (
        "ia_automedicion",
        "1.1.0",
        ["/api/ia", "/api/ia-uso"],
        1,
        ["automedición SOLO con disparo explícito del usuario"],
        False,
    ),
    (
        "diagnostico",
        "1.1.0",
        ["/api/diagnostico"],
        2,
        ["datos multi-tenant con login propio"],
        True,
    ),
    (
        "formulario2",
        "1.1.0",
        ["/api/formulario2"],
        2,
        ["declaraciones y datos de cierre"],
        True,
    ),
    (
        "bcf",
        "1.1.0",
        ["/api/bcf"],
        2,
        ["topics BCF vía sidecar :9270"],
        False,
    ),
    (
        "pdf",
        "1.1.0",
        ["/api/pdf"],
        2,
        ["generación de dossier/informes"],
        False,
    ),
    (
        "plataforma",
        "1.1.0",
        ["/api"],
        1,
        ["login/session/audit/health"],
        False,
    ),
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


def _aplicar_seed() -> None:
    bind = op.get_bind()

    limpiar = sa.text(f"DELETE FROM {TABLA} WHERE id NOT IN :ids").bindparams(
        sa.bindparam("ids", expanding=True)
    )
    bind.execute(limpiar, {"ids": [modulo[0] for modulo in SEED_MODULOS]})

    upsert = sa.text(
        f"""
        INSERT INTO {TABLA} (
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
    )
    for orden, (modulo_id, version, prefijos, autonomia, permite, gate) in enumerate(
        SEED_MODULOS, start=1
    ):
        bind.execute(
            upsert,
            {
                "id": modulo_id,
                "version": version,
                "orden": orden,
                "prefijos_ruta": json.dumps(prefijos, ensure_ascii=False),
                "autonomia": autonomia,
                "permite": json.dumps(permite, ensure_ascii=False),
                "gate_humano_borrado": gate,
            },
        )


def upgrade() -> None:
    _exigir_rol_de_ejecucion()

    op.create_table(
        TABLA,
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("version", sa.String(length=20), nullable=False),
        sa.Column("orden", sa.SmallInteger(), nullable=False),
        sa.Column("prefijos_ruta", postgresql.JSONB(), nullable=False),
        sa.Column("autonomia", sa.SmallInteger(), nullable=False),
        sa.Column("permite", postgresql.JSONB(), nullable=False),
        sa.Column("gate_humano_borrado", sa.Boolean(), nullable=False),
        sa.CheckConstraint("autonomia BETWEEN 0 AND 2", name="ck_modulos_contrato_autonomia"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("orden", name="uq_modulos_contrato_orden"),
    )

    _aplicar_seed()

    op.execute(f"REVOKE ALL PRIVILEGES ON {TABLA} FROM PUBLIC")
    op.execute(f"REVOKE ALL PRIVILEGES ON {TABLA} FROM {TENANT}")
    op.execute(f"GRANT SELECT ON {TABLA} TO {TENANT}")
    op.execute(f"REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON {TABLA} FROM {TENANT}")


def downgrade() -> None:
    op.execute(f"REVOKE ALL PRIVILEGES ON {TABLA} FROM {TENANT}")
    op.drop_table(TABLA)
