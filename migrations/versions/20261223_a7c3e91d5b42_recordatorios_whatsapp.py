"""recordatorios whatsapp

Revision ID: a7c3e91d5b42
Revises: 94ff891aae2b
Create Date: 2026-12-23 12:00:00.000000-03:00

"""

from collections.abc import Sequence
from datetime import date

import sqlalchemy as sa
from alembic import op

revision: str = "a7c3e91d5b42"
down_revision: str | Sequence[str] | None = "94ff891aae2b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNAS_NUEVAS = (
    "recordatorios_por_correo",
    "recordatorios_por_whatsapp",
    "telefono_internacional",
    "telefono_alternativo_internacional",
)


def upgrade() -> None:
    for columna in _COLUMNAS_NUEVAS:
        op.add_column(
            "cliente",
            sa.Column(columna, sa.Boolean(), server_default=sa.text("false"), nullable=False),
        )
    op.create_table(
        "aviso_whatsapp",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("enviado", sa.Boolean(), server_default=sa.text("false"), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["cliente_id"], ["cliente.id"], name=op.f("fk_aviso_whatsapp_cliente_id_cliente")
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["usuario.id"], name=op.f("fk_aviso_whatsapp_created_by_usuario")
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"], ["usuario.id"], name=op.f("fk_aviso_whatsapp_updated_by_usuario")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_aviso_whatsapp")),
        sa.UniqueConstraint("cliente_id", "fecha", name=op.f("uq_aviso_whatsapp_cliente_fecha")),
    )
    op.create_index(
        op.f("ix_aviso_whatsapp_cliente_id"), "aviso_whatsapp", ["cliente_id"], unique=False
    )
    # Los clientes que hoy ya tienen un recordatorio vigente conservan el aviso:
    # se les marca el consentimiento en los dos canales.
    # El día se pasa desde Python: CURRENT_DATE depende de la zona horaria de la sesión.
    op.execute(
        sa.text(
            """
        UPDATE cliente
        SET recordatorios_por_correo = true, recordatorios_por_whatsapp = true
        WHERE id IN (
            SELECT p.cliente_id FROM vacuna r JOIN paciente p ON p.id = r.paciente_id
            WHERE r.enviar_recordatorio AND NOT r.anulado
              AND r.fecha_proxima_dosis >= :hoy
            UNION
            SELECT p.cliente_id FROM antirrabica r JOIN paciente p ON p.id = r.paciente_id
            WHERE r.enviar_recordatorio AND NOT r.anulado
              AND r.fecha_proximo_refuerzo >= :hoy
            UNION
            SELECT p.cliente_id FROM desparasitacion r JOIN paciente p ON p.id = r.paciente_id
            WHERE r.enviar_recordatorio AND NOT r.anulado
              AND r.fecha_proximo_tratamiento >= :hoy
            UNION
            SELECT p.cliente_id FROM consulta r JOIN paciente p ON p.id = r.paciente_id
            WHERE r.enviar_recordatorio AND NOT r.anulado
              AND r.fecha_control >= :hoy
        )
        """
        ).bindparams(hoy=date.today())
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_aviso_whatsapp_cliente_id"), table_name="aviso_whatsapp")
    op.drop_table("aviso_whatsapp")
    for columna in reversed(_COLUMNAS_NUEVAS):
        op.drop_column("cliente", columna)
