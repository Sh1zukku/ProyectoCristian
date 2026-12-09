from typing import TYPE_CHECKING

from sqlalchemy import String, Text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from docvet.db.base import Base
from docvet.db.mixins import AuditoriaMixin, TimestampMixin

if TYPE_CHECKING:
    from docvet.models.paciente import Paciente

UQ_DNI_CUIT = "uq_cliente_dni_cuit"


class Cliente(TimestampMixin, AuditoriaMixin, Base):
    __tablename__ = "cliente"

    id: Mapped[int] = mapped_column(primary_key=True)

    # Datos personales
    nombre: Mapped[str] = mapped_column(String(120))
    apellido: Mapped[str] = mapped_column(String(120))
    # Solo dígitos; opcional, pero único si se carga.
    dni_cuit: Mapped[str | None] = mapped_column(String(20), unique=True)
    observaciones: Mapped[str | None] = mapped_column(Text)

    # Domicilio
    calle: Mapped[str | None] = mapped_column(String(120))
    numero: Mapped[str | None] = mapped_column(String(120))
    localidad: Mapped[str | None] = mapped_column(String(120))
    provincia: Mapped[str | None] = mapped_column(String(120))
    cp: Mapped[str | None] = mapped_column(String(10))

    # Contacto
    telefono: Mapped[str | None] = mapped_column(String(120))
    telefono_alternativo: Mapped[str | None] = mapped_column(String(120))
    correo: Mapped[str | None] = mapped_column(String(254))

    # Baja lógica: el cliente no se borra, deja de aparecer en la búsqueda normal.
    activo: Mapped[bool] = mapped_column(default=True, server_default=true())
    motivo_baja: Mapped[str | None] = mapped_column(Text)

    pacientes: Mapped[list["Paciente"]] = relationship(
        back_populates="cliente", order_by="Paciente.nombre"
    )

    def __repr__(self) -> str:
        return f"Cliente(id={self.id!r}, apellido={self.apellido!r}, nombre={self.nombre!r})"
