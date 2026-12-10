from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, false, func
from sqlalchemy.orm import Mapped, declared_attr, mapped_column


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AuditoriaMixin:
    """Quién creó y quién modificó por última vez el registro.

    Es opcional porque el primer usuario (el propietario) se crea sin actor.
    """

    @declared_attr
    def created_by(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("usuario.id"))

    @declared_attr
    def updated_by(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("usuario.id"))


class AnuladoMixin:
    """Baja lógica de un registro médico: nunca se borra, se anula con motivo.

    Cada modelo agrega ``check_anulacion()`` a su ``__table_args__``.
    """

    anulado: Mapped[bool] = mapped_column(default=False, server_default=false())
    motivo_anulacion: Mapped[str | None] = mapped_column(Text)
    anulado_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @declared_attr
    def anulado_by(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("usuario.id"))


def check_anulacion() -> CheckConstraint:
    """Un registro está anulado si y solo si tiene motivo y fecha de anulación."""
    return CheckConstraint(
        "anulado = (motivo_anulacion IS NOT NULL AND anulado_at IS NOT NULL)",
        name="anulacion_consistente",
    )
