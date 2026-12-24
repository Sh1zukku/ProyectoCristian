from typing import TYPE_CHECKING

from sqlalchemy import String, Text, false, true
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
    # Los números sin código de país se toman como argentinos; estas marcas dicen
    # que el número ya trae el código de otro país.
    telefono_internacional: Mapped[bool] = mapped_column(default=False, server_default=false())
    telefono_alternativo_internacional: Mapped[bool] = mapped_column(
        default=False, server_default=false()
    )

    # Consentimiento del cliente para recibir recordatorios, por canal.
    recordatorios_por_correo: Mapped[bool] = mapped_column(default=False, server_default=false())
    recordatorios_por_whatsapp: Mapped[bool] = mapped_column(default=False, server_default=false())

    # Baja lógica: el cliente no se borra, deja de aparecer en la búsqueda normal.
    activo: Mapped[bool] = mapped_column(default=True, server_default=true())
    motivo_baja: Mapped[str | None] = mapped_column(Text)

    pacientes: Mapped[list["Paciente"]] = relationship(
        back_populates="cliente", order_by="Paciente.nombre"
    )

    @property
    def acepta_recordatorios(self) -> bool:
        return bool(self.recordatorios_por_correo or self.recordatorios_por_whatsapp)

    def __repr__(self) -> str:
        return f"Cliente(id={self.id!r}, apellido={self.apellido!r}, nombre={self.nombre!r})"
