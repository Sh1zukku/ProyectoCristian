"""Recordatorios por correo: lo último que se sabe de cada aviso y la configuración."""

from datetime import date, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from docvet.db.base import Base
from docvet.db.mixins import AuditoriaMixin, TimestampMixin

CK_UN_SOLO_REGISTRO = "ck_recordatorio_un_solo_registro"
CK_CONFIG_UNA_FILA = "ck_config_recordatorios_una_fila"
CK_CONFIG_HORA = "ck_config_recordatorios_hora_valida"


class EstadoRecordatorio(StrEnum):
    # La fila existe, con su clave, antes de hablar con Google.
    PENDIENTE = "pendiente"
    PROGRAMADO = "programado"
    ENVIADO = "enviado"
    CANCELADO = "cancelado"
    FALLIDO = "fallido"


class Recordatorio(TimestampMixin, Base):
    """El aviso de un registro médico, tal como lo confirmó Google por última vez.

    Qué debería estar programado no se guarda acá: se calcula con los datos del
    registro, del animal y del cliente.
    """

    __tablename__ = "recordatorio"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(vacuna_id, antirrabica_id, desparasitacion_id, consulta_id) = 1",
            name="un_solo_registro",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Identifica el aviso en Google: un reintento usa la misma y no lo duplica.
    clave: Mapped[UUID] = mapped_column(unique=True, default=uuid4)
    vacuna_id: Mapped[int | None] = mapped_column(ForeignKey("vacuna.id"), unique=True)
    antirrabica_id: Mapped[int | None] = mapped_column(ForeignKey("antirrabica.id"), unique=True)
    desparasitacion_id: Mapped[int | None] = mapped_column(
        ForeignKey("desparasitacion.id"), unique=True
    )
    consulta_id: Mapped[int | None] = mapped_column(ForeignKey("consulta.id"), unique=True)

    fecha: Mapped[date]
    # SHA-256 del contenido que Google confirmó.
    huella: Mapped[str | None] = mapped_column(String(64))
    estado: Mapped[EstadoRecordatorio] = mapped_column(
        Enum(
            EstadoRecordatorio,
            native_enum=False,
            create_constraint=True,
            length=20,
            name="estado_recordatorio_valido",
            values_callable=lambda enum: [miembro.value for miembro in enum],
        ),
        default=EstadoRecordatorio.PENDIENTE,
    )
    detalle: Mapped[str | None] = mapped_column(Text)
    enviado_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def __repr__(self) -> str:
        return f"Recordatorio(id={self.id!r}, fecha={self.fecha!r}, estado={self.estado!r})"


class ConfigRecordatorios(TimestampMixin, AuditoriaMixin, Base):
    """Una sola fila: va en la base para configurarla una vez para todas las PCs."""

    __tablename__ = "config_recordatorios"
    __table_args__ = (
        CheckConstraint("id = 1", name="una_fila"),
        # A las 20 se dan por fallidos los del día: más tarde no saldría ninguno.
        CheckConstraint("hora_envio BETWEEN 0 AND 19", name="hora_valida"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1, autoincrement=False)
    activo: Mapped[bool] = mapped_column(default=False, server_default=false())
    url: Mapped[str | None] = mapped_column(Text)
    clave_secreta: Mapped[str] = mapped_column(String(128))
    nombre_veterinaria: Mapped[str] = mapped_column(String(120))
    telefono: Mapped[str | None] = mapped_column(String(120))
    hora_envio: Mapped[int] = mapped_column(default=7, server_default="7")
    ultima_comunicacion: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ultimo_error: Mapped[str | None] = mapped_column(Text)
    version_script: Mapped[int | None]

    def __repr__(self) -> str:
        return f"ConfigRecordatorios(activo={self.activo!r})"
