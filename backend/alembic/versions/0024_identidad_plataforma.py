"""identidad de plataforma separada de los usuarios de estudio

Revision ID: 0024_identidad_plataforma
Revises: 0023_codigo_usuario
Create Date: 2026-10-26

Mueve los admins de plataforma de ``users`` a ``platform_admins`` y deja
``users`` como tabla exclusiva de usuarios de estudio:

* ``users.asiento_id`` pasa a NOT NULL;
* ``users.role`` se limita a los seis roles de estudio;
* ``users.codigo`` no puede usar el prefijo reservado ``TER-PLAT-``;
* ``platform_admins`` no tiene asiento ni rol de estudio y no es visible para
  ``terralia_app``;
* un trigger impide emails duplicados dentro y entre ambas tablas.

El preflight es fail-closed: si encuentra datos que no encajan, aborta antes
de tocar nada. La migración conserva hashes, códigos y fechas.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0024_identidad_plataforma"
down_revision: str | None = "0023_codigo_usuario"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ids(bind: sa.Connection, sql: str) -> list[str]:
    return [str(fila[0]) for fila in bind.execute(sa.text(sql)).all()]


def _preflight(bind: sa.Connection) -> None:
    problemas: list[str] = []

    huerfanos = _ids(
        bind,
        "SELECT id FROM users WHERE asiento_id IS NULL AND role <> 'admin'",
    )
    if huerfanos:
        problemas.append(
            "usuarios huérfanos sin asiento (asiento_id NULL): " + ", ".join(huerfanos)
        )

    desconocidos = [
        str(fila[0])
        for fila in bind.execute(
            sa.text(
                "SELECT DISTINCT role FROM users WHERE role NOT IN "
                "('socio','estudio','admin','tecnico','delineante','operator')"
            )
        ).all()
    ]
    if desconocidos:
        problemas.append("roles desconocidos en users: " + ", ".join(desconocidos))

    duplicados_estudio = [
        f"{fila[0]} ({fila[1]} filas)"
        for fila in bind.execute(
            sa.text(
                "SELECT min(id::text), count(*) FROM users "
                "WHERE asiento_id IS NOT NULL "
                "GROUP BY lower(email) HAVING count(*) > 1"
            )
        ).all()
    ]
    if duplicados_estudio:
        problemas.append(
            "emails duplicados entre usuarios de estudio: "
            + ", ".join(duplicados_estudio)
        )

    duplicados_plataforma = [
        f"{fila[0]} ({fila[1]} filas)"
        for fila in bind.execute(
            sa.text(
                "SELECT min(id::text), count(*) FROM users "
                "WHERE role = 'admin' AND asiento_id IS NULL "
                "GROUP BY lower(email) HAVING count(*) > 1"
            )
        ).all()
    ]
    if duplicados_plataforma:
        problemas.append(
            "emails duplicados entre admins de plataforma: "
            + ", ".join(duplicados_plataforma)
        )

    cruzados = [
        f"{fila[0]} / {fila[1]}"
        for fila in bind.execute(
            sa.text(
                "SELECT u.id::text, p.id::text FROM users u "
                "JOIN users p ON lower(u.email) = lower(p.email) "
                "WHERE u.asiento_id IS NOT NULL "
                "AND p.role = 'admin' AND p.asiento_id IS NULL"
            )
        ).all()
    ]
    if cruzados:
        problemas.append(
            "emails compartidos entre estudio y plataforma: " + ", ".join(cruzados)
        )

    estudios_plat = [
        f"{fila[0]} / {fila[1]}"
        for fila in bind.execute(
            sa.text(
                "SELECT id::text, codigo FROM asientos "
                "WHERE upper(codigo) = 'PLAT' OR upper(codigo) LIKE 'PLAT-%'"
            )
        ).all()
    ]
    if estudios_plat:
        problemas.append(
            "estudios con código reservado PLAT: " + ", ".join(estudios_plat)
        )

    codigos_plataforma_en_estudio = [
        f"{fila[0]} / {fila[1]}"
        for fila in bind.execute(
            sa.text(
                "SELECT id::text, codigo FROM users "
                "WHERE asiento_id IS NOT NULL AND upper(codigo) LIKE 'TER-PLAT-%'"
            )
        ).all()
    ]
    if codigos_plataforma_en_estudio:
        problemas.append(
            "usuarios de estudio con código TER-PLAT-: "
            + ", ".join(codigos_plataforma_en_estudio)
        )

    codigos_plataforma_invalidos = [
        f"{fila[0]} / {fila[1]}"
        for fila in bind.execute(
            sa.text(
                "SELECT id::text, codigo FROM users "
                "WHERE role = 'admin' AND asiento_id IS NULL "
                "AND codigo IS NOT NULL AND upper(codigo) NOT LIKE 'TER-PLAT-%'"
            )
        ).all()
    ]
    if codigos_plataforma_invalidos:
        problemas.append(
            "admins de plataforma con código distinto de TER-PLAT-: "
            + ", ".join(codigos_plataforma_invalidos)
        )

    if problemas:
        raise RuntimeError(
            "Migración 0024 abortada; corrige estos datos antes de repetirla: "
            + " | ".join(problemas)
        )


def upgrade() -> None:
    bind = op.get_bind()
    _preflight(bind)

    op.create_table(
        "platform_admins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("codigo", sa.String(length=64), nullable=True),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.true(), nullable=False
        ),
        sa.Column("last_login", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "codigo IS NULL OR upper(codigo) LIKE 'TER-PLAT-%'",
            name="ck_platform_admins_codigo",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_platform_admins_codigo"),
        "platform_admins",
        ["codigo"],
        unique=True,
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_platform_admins_email_lower "
        "ON platform_admins (lower(email))"
    )

    bind.execute(
        sa.text(
            """
            INSERT INTO platform_admins (
                id, email, codigo, hashed_password, full_name, is_active,
                last_login, created_at, updated_at
            )
            SELECT id, email, codigo, hashed_password, full_name, is_active,
                   last_login, created_at, updated_at
            FROM users
            WHERE role = 'admin' AND asiento_id IS NULL
            """
        )
    )
    bind.execute(
        sa.text("DELETE FROM users WHERE role = 'admin' AND asiento_id IS NULL")
    )

    op.alter_column(
        "users", "asiento_id", existing_type=sa.Uuid(), nullable=False
    )
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_role")
    op.create_check_constraint(
        "ck_users_role",
        "users",
        "role IN ('socio','estudio','admin','tecnico','delineante','operator')",
    )
    op.execute(
        "ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_codigo_no_plataforma"
    )
    op.create_check_constraint(
        "ck_users_codigo_no_plataforma",
        "users",
        "codigo IS NULL OR upper(codigo) NOT LIKE 'TER-PLAT-%'",
    )
    op.execute("DROP INDEX IF EXISTS uq_users_email_lower")
    op.execute("CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email))")

    op.execute("ALTER TABLE platform_admins ENABLE ROW LEVEL SECURITY")
    op.execute("REVOKE ALL PRIVILEGES ON platform_admins FROM PUBLIC")
    op.execute("REVOKE ALL PRIVILEGES ON platform_admins FROM terralia_app")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION validar_email_identidad() RETURNS trigger
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM users
                WHERE lower(email) = lower(NEW.email)
                  AND NOT (TG_TABLE_NAME = 'users' AND id = NEW.id)
            ) OR EXISTS (
                SELECT 1 FROM platform_admins
                WHERE lower(email) = lower(NEW.email)
                  AND NOT (TG_TABLE_NAME = 'platform_admins' AND id = NEW.id)
            ) THEN
                RAISE EXCEPTION 'EMAIL_YA_EXISTE' USING ERRCODE = '23505';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute("GRANT EXECUTE ON FUNCTION validar_email_identidad() TO terralia_app")
    op.execute("DROP TRIGGER IF EXISTS trg_users_email_unico ON users")
    op.execute(
        "CREATE TRIGGER trg_users_email_unico "
        "BEFORE INSERT OR UPDATE OF email ON users "
        "FOR EACH ROW EXECUTE FUNCTION validar_email_identidad()"
    )
    op.execute("DROP TRIGGER IF EXISTS trg_platform_admins_email_unico ON platform_admins")
    op.execute(
        "CREATE TRIGGER trg_platform_admins_email_unico "
        "BEFORE INSERT OR UPDATE OF email ON platform_admins "
        "FOR EACH ROW EXECUTE FUNCTION validar_email_identidad()"
    )

    op.execute(
        "ALTER TABLE asientos DROP CONSTRAINT IF EXISTS ck_asientos_codigo_no_plataforma"
    )
    op.create_check_constraint(
        "ck_asientos_codigo_no_plataforma",
        "asientos",
        "upper(codigo) <> 'PLAT' AND upper(codigo) NOT LIKE 'PLAT-%'",
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE asientos DROP CONSTRAINT IF EXISTS ck_asientos_codigo_no_plataforma"
    )
    op.execute("DROP TRIGGER IF EXISTS trg_platform_admins_email_unico ON platform_admins")
    op.execute("DROP TRIGGER IF EXISTS trg_users_email_unico ON users")
    op.execute("DROP FUNCTION IF EXISTS validar_email_identidad()")

    op.execute("DROP INDEX IF EXISTS uq_users_email_lower")
    op.execute(
        "ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_codigo_no_plataforma"
    )
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_role")
    op.alter_column(
        "users", "asiento_id", existing_type=sa.Uuid(), nullable=True
    )

    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            INSERT INTO users (
                id, email, codigo, hashed_password, full_name, role,
                is_active, last_login, created_at, updated_at, asiento_id
            )
            SELECT id, email, codigo, hashed_password, full_name, 'admin',
                   is_active, last_login, created_at, updated_at, NULL
            FROM platform_admins
            """
        )
    )

    op.drop_index("uq_platform_admins_email_lower", table_name="platform_admins")
    op.drop_index(
        op.f("ix_platform_admins_codigo"), table_name="platform_admins"
    )
    op.drop_table("platform_admins")
