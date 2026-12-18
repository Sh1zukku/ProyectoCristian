"""Copia de seguridad en Drive: una sola configuración y el estado de la última copia."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, Text, true
from sqlalchemy.orm import Mapped, mapped_column

from docvet.db.base import Base
from docvet.db.mixins import AuditoriaMixin, TimestampMixin

CK_CONFIG_RESPALDO_UNA_FILA = "ck_config_respaldo_una_fila"


class ConfigRespaldo(TimestampMixin, AuditoriaMixin, Base):
    """Una sola fila: va en la base para que todas las PCs sepan cuándo fue la última copia."""

    __tablename__ = "config_respaldo"
    __table_args__ = (CheckConstraint("id = 1", name="una_fila"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1, autoincrement=False)
    activo: Mapped[bool] = mapped_column(default=True, server_default=true())
    ultima_copia: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultimo_intento: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultimo_error: Mapped[str | None] = mapped_column(Text)
    ultimo_archivo: Mapped[str | None] = mapped_column(String(255))

    def __repr__(self) -> str:
        return f"ConfigRespaldo(activo={self.activo!r}, ultima_copia={self.ultima_copia!r})"
