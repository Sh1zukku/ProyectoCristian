"""Recordatorios por WhatsApp: qué clientes ya fueron avisados en cada fecha."""

from datetime import date

from sqlalchemy import ForeignKey, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from docvet.db.base import Base
from docvet.db.mixins import AuditoriaMixin, TimestampMixin

UQ_AVISO_CLIENTE_FECHA = "uq_aviso_whatsapp_cliente_fecha"


class AvisoWhatsapp(TimestampMixin, AuditoriaMixin, Base):
    """La marca «Enviado» de un cliente para los avisos de una fecha."""

    __tablename__ = "aviso_whatsapp"
    __table_args__ = (UniqueConstraint("cliente_id", "fecha", name=UQ_AVISO_CLIENTE_FECHA),)

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("cliente.id"), index=True)
    fecha: Mapped[date]
    enviado: Mapped[bool] = mapped_column(default=False, server_default=false())
