from datetime import date
from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, ForeignKey, String, Text, false, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from docvet.db.base import Base
from docvet.db.mixins import AuditoriaMixin, TimestampMixin
from docvet.models.cliente import Cliente

CK_EDAD_UNICA = "ck_paciente_edad_unica"
CK_FALLECIMIENTO = "ck_paciente_fallecimiento_con_fecha"


class Sexo(StrEnum):
    MACHO = "macho"
    HEMBRA = "hembra"
    DESCONOCIDO = "desconocido"


class Paciente(TimestampMixin, AuditoriaMixin, Base):
    __tablename__ = "paciente"
    __table_args__ = (
        # O fecha de nacimiento, o edad declarada (o ninguna), nunca las dos.
        CheckConstraint(
            "fecha_nacimiento IS NULL OR ("
            "edad_declarada_anios IS NULL AND edad_declarada_meses IS NULL"
            " AND edad_declarada_fecha IS NULL)",
            name="edad_unica",
        ),
        CheckConstraint(
            "edad_declarada_meses IS NULL OR edad_declarada_meses BETWEEN 0 AND 11",
            name="meses_validos",
        ),
        # Un fallecido siempre tiene fecha de fallecimiento, y solo él la tiene.
        CheckConstraint(
            "fallecido = (fecha_fallecimiento IS NOT NULL)",
            name="fallecimiento_con_fecha",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    cliente_id: Mapped[int] = mapped_column(ForeignKey("cliente.id"), index=True)

    nombre: Mapped[str] = mapped_column(String(120))
    # Especie y raza: texto libre que carga el veterinario (no un catálogo).
    especie: Mapped[str] = mapped_column(String(60))
    raza: Mapped[str | None] = mapped_column(String(120))
    color: Mapped[str | None] = mapped_column(String(120))
    sexo: Mapped[Sexo] = mapped_column(
        Enum(
            Sexo,
            native_enum=False,
            create_constraint=True,
            length=20,
            name="sexo_valido",
            values_callable=lambda enum: [miembro.value for miembro in enum],
        ),
        default=Sexo.DESCONOCIDO,
        server_default=Sexo.DESCONOCIDO.value,
    )
    castrado: Mapped[bool | None]

    # Edad: con fecha de nacimiento, o con la edad declarada al momento de cargarla.
    fecha_nacimiento: Mapped[date | None]
    edad_declarada_anios: Mapped[int | None]
    edad_declarada_meses: Mapped[int | None]
    edad_declarada_fecha: Mapped[date | None]

    activo: Mapped[bool] = mapped_column(default=True, server_default=true())
    motivo_baja: Mapped[str | None] = mapped_column(Text)
    fallecido: Mapped[bool] = mapped_column(default=False, server_default=false())
    # La edad de un fallecido se calcula hasta esta fecha.
    fecha_fallecimiento: Mapped[date | None]

    cliente: Mapped[Cliente] = relationship(back_populates="pacientes")

    def __repr__(self) -> str:
        return f"Paciente(id={self.id!r}, nombre={self.nombre!r})"
