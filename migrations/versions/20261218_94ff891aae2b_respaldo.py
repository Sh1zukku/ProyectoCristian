"""respaldo

Revision ID: 94ff891aae2b
Revises: cc6d044b76c3
Create Date: 2026-12-18 12:17:29.242174-03:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "94ff891aae2b"
down_revision: str | Sequence[str] | None = "cc6d044b76c3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "config_respaldo",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("ultima_copia", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ultimo_intento", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ultimo_error", sa.Text(), nullable=True),
        sa.Column("ultimo_archivo", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_config_respaldo_una_fila")),
        sa.ForeignKeyConstraint(
            ["created_by"], ["usuario.id"], name=op.f("fk_config_respaldo_created_by_usuario")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["usuario.id"], name=op.f("fk_config_respaldo_updated_by_usuario")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_config_respaldo")),
    )


def downgrade() -> None:
    op.drop_table("config_respaldo")
