"""Historial sanitario de cada paciente: vacunas, antirrábica y desparasitaciones."""

from datetime import date
from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, ForeignKey, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from docvet.db.base import Base
from docvet.db.mixins import AnuladoMixin, AuditoriaMixin, TimestampMixin, check_anulacion
from docvet.models.paciente import Paciente

CK_VACUNA_PROXIMA = "ck_vacuna_proxima_fecha_posterior"
CK_VACUNA_ANULACION = "ck_vacuna_anulacion_consistente"
CK_ANTIRRABICA_PROXIMA = "ck_antirrabica_proxima_fecha_posterior"
CK_ANTIRRABICA_ANULACION = "ck_antirrabica_anulacion_consistente"
CK_DESPARASITACION_PROXIMA = "ck_desparasitacion_proxima_fecha_posterior"
CK_DESPARASITACION_ANULACION = "ck_desparasitacion_anulacion_consistente"


class TipoDesparasitacion(StrEnum):
    INTERNA = "interna"
    EXTERNA = "externa"


def _check_proxima(proxima: str, aplicacion: str) -> CheckConstraint:
    return CheckConstraint(
        f"{proxima} IS NULL OR {proxima} > {aplicacion}", name="proxima_fecha_posterior"
    )


class _RegistroSanitario(TimestampMixin, AuditoriaMixin, AnuladoMixin):
    id: Mapped[int] = mapped_column(primary_key=True)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("paciente.id"), index=True)
    # En la base es falso: lo cargado antes de esta función no genera avisos.
    enviar_recordatorio: Mapped[bool] = mapped_column(default=True, server_default=false())


class Vacuna(_RegistroSanitario, Base):
    __tablename__ = "vacuna"
    __table_args__ = (
        _check_proxima("fecha_proxima_dosis", "fecha_aplicacion"),
        check_anulacion(),
    )

    nombre_comercial: Mapped[str] = mapped_column(String(120))
    laboratorio: Mapped[str | None] = mapped_column(String(120))
    numero_lote: Mapped[str | None] = mapped_column(String(120))
    fecha_aplicacion: Mapped[date]
    fecha_proxima_dosis: Mapped[date | None]

    paciente: Mapped[Paciente] = relationship()

    def __repr__(self) -> str:
        return f"Vacuna(id={self.id!r}, nombre_comercial={self.nombre_comercial!r})"


class Antirrabica(_RegistroSanitario, Base):
    __tablename__ = "antirrabica"
    __table_args__ = (
        _check_proxima("fecha_proximo_refuerzo", "fecha_administracion"),
        check_anulacion(),
    )

    marca_comercial: Mapped[str] = mapped_column(String(120))
    principio_activo: Mapped[str] = mapped_column(String(120))
    fecha_administracion: Mapped[date]
    dosis: Mapped[str] = mapped_column(String(60))
    fecha_proximo_refuerzo: Mapped[date | None]

    paciente: Mapped[Paciente] = relationship()

    def __repr__(self) -> str:
        return f"Antirrabica(id={self.id!r}, marca_comercial={self.marca_comercial!r})"


class Desparasitacion(_RegistroSanitario, Base):
    __tablename__ = "desparasitacion"
    __table_args__ = (
        _check_proxima("fecha_proximo_tratamiento", "fecha_administracion"),
        check_anulacion(),
    )

    tipo: Mapped[TipoDesparasitacion] = mapped_column(
        Enum(
            TipoDesparasitacion,
            native_enum=False,
            create_constraint=True,
            length=20,
            name="tipo_desparasitacion_valido",
            values_callable=lambda enum: [miembro.value for miembro in enum],
        )
    )
    marca_comercial: Mapped[str] = mapped_column(String(120))
    principio_activo: Mapped[str] = mapped_column(String(120))
    fecha_administracion: Mapped[date]
    dosis: Mapped[str] = mapped_column(String(60))
    fecha_proximo_tratamiento: Mapped[date | None]

    paciente: Mapped[Paciente] = relationship()

    def __repr__(self) -> str:
        return f"Desparasitacion(id={self.id!r}, tipo={self.tipo!r})"
