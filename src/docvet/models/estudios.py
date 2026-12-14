"""Estudios complementarios del paciente, con sus archivos adjuntos y sus movimientos.

- Un estudio puede moverse a otro paciente: cada movimiento queda en
  ``estudio_movimiento``.
- El contenido de un adjunto es ``deferred``: leer la fila no trae el binario.
- Un adjunto equivocado se anula; el propietario puede después eliminarlo, lo que
  vacía el contenido y conserva el resto de la fila como constancia.
"""

from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    false,
    text,
)
from sqlalchemy.orm import Mapped, declared_attr, deferred, mapped_column, relationship

from docvet.db.base import Base
from docvet.db.mixins import AnuladoMixin, AuditoriaMixin, TimestampMixin, check_anulacion
from docvet.models.clinica import Consulta, _enum_texto
from docvet.models.paciente import Paciente

CK_ESTUDIO_ANULACION = "ck_estudio_anulacion_consistente"
CK_ADJUNTO_TAMANO = "ck_estudio_adjunto_tamano_positivo"
CK_ADJUNTO_CONTENIDO = "ck_estudio_adjunto_contenido_si_no_eliminado"
CK_ADJUNTO_ELIMINACION = "ck_estudio_adjunto_eliminacion_consistente"
CK_ADJUNTO_ELIMINADO_ANULADO = "ck_estudio_adjunto_eliminado_anulado"
CK_ADJUNTO_ANULACION = "ck_estudio_adjunto_anulacion_consistente"
UQ_ADJUNTO_SHA_ACTIVO = "uq_estudio_adjunto_sha256_activo"
CK_MOVIMIENTO_DISTINTO = "ck_estudio_movimiento_destino_distinto"


class TipoEstudio(StrEnum):
    LABORATORIO = "laboratorio"
    RADIOGRAFIA = "radiografia"
    ECOGRAFIA = "ecografia"
    CITOLOGIA = "citologia"
    OTRO = "otro"

    @property
    def etiqueta(self) -> str:
        return _ETIQUETAS[self]


_ETIQUETAS = {
    TipoEstudio.LABORATORIO: "Laboratorio",
    TipoEstudio.RADIOGRAFIA: "Radiografía",
    TipoEstudio.ECOGRAFIA: "Ecografía",
    TipoEstudio.CITOLOGIA: "Citología",
    TipoEstudio.OTRO: "Otro",
}


class Estudio(TimestampMixin, AuditoriaMixin, AnuladoMixin, Base):
    __tablename__ = "estudio"
    __table_args__ = (check_anulacion(),)

    id: Mapped[int] = mapped_column(primary_key=True)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("paciente.id"), index=True)
    consulta_id: Mapped[int | None] = mapped_column(ForeignKey("consulta.id"), index=True)
    tipo: Mapped[TipoEstudio] = mapped_column(_enum_texto(TipoEstudio, "tipo_estudio_valido"))
    fecha: Mapped[date]
    descripcion: Mapped[str] = mapped_column(Text)
    interpretacion: Mapped[str | None] = mapped_column(Text)
    # Control de ediciones simultáneas: aumenta al editar, mover y anular.
    version: Mapped[int] = mapped_column(default=1, server_default="1")

    paciente: Mapped[Paciente] = relationship()
    consulta: Mapped[Consulta | None] = relationship()
    adjuntos: Mapped[list["EstudioAdjunto"]] = relationship(
        back_populates="estudio", lazy="selectin", order_by="EstudioAdjunto.id"
    )
    movimientos: Mapped[list["EstudioMovimiento"]] = relationship(
        back_populates="estudio", lazy="selectin", order_by="EstudioMovimiento.id"
    )

    def __repr__(self) -> str:
        return f"Estudio(id={self.id!r}, tipo={self.tipo!r}, fecha={self.fecha!r})"


class EstudioAdjunto(TimestampMixin, AuditoriaMixin, AnuladoMixin, Base):
    __tablename__ = "estudio_adjunto"
    __table_args__ = (
        CheckConstraint("tamano_bytes > 0", name="tamano_positivo"),
        CheckConstraint("eliminado = (contenido IS NULL)", name="contenido_si_no_eliminado"),
        CheckConstraint(
            "eliminado = (motivo_eliminacion IS NOT NULL"
            " AND eliminado_at IS NOT NULL AND eliminado_by IS NOT NULL)",
            name="eliminacion_consistente",
        ),
        CheckConstraint("NOT eliminado OR anulado", name="eliminado_anulado"),
        check_anulacion(),
        # El mismo archivo no se sube dos veces al mismo estudio (sin contar los anulados).
        Index(
            UQ_ADJUNTO_SHA_ACTIVO,
            "estudio_id",
            "sha256",
            unique=True,
            postgresql_where=text("NOT anulado"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    estudio_id: Mapped[int] = mapped_column(ForeignKey("estudio.id"), index=True)
    nombre_archivo: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(100))
    tamano_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    contenido: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))

    eliminado: Mapped[bool] = mapped_column(default=False, server_default=false())
    motivo_eliminacion: Mapped[str | None] = mapped_column(Text)
    eliminado_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @declared_attr
    def eliminado_by(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("usuario.id"))

    estudio: Mapped[Estudio] = relationship(back_populates="adjuntos")

    def __repr__(self) -> str:
        return f"EstudioAdjunto(id={self.id!r}, nombre_archivo={self.nombre_archivo!r})"


class EstudioMovimiento(TimestampMixin, AuditoriaMixin, Base):
    """Constancia de que un estudio pasó de un paciente a otro. Solo se inserta."""

    __tablename__ = "estudio_movimiento"
    __table_args__ = (
        CheckConstraint("paciente_origen_id <> paciente_destino_id", name="destino_distinto"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    estudio_id: Mapped[int] = mapped_column(ForeignKey("estudio.id"), index=True)
    paciente_origen_id: Mapped[int] = mapped_column(ForeignKey("paciente.id"))
    paciente_destino_id: Mapped[int] = mapped_column(ForeignKey("paciente.id"))
    consulta_origen_id: Mapped[int | None] = mapped_column(ForeignKey("consulta.id"))
    consulta_destino_id: Mapped[int | None] = mapped_column(ForeignKey("consulta.id"))
    motivo: Mapped[str] = mapped_column(Text)

    estudio: Mapped[Estudio] = relationship(back_populates="movimientos")

    def __repr__(self) -> str:
        return f"EstudioMovimiento(id={self.id!r}, estudio_id={self.estudio_id!r})"
