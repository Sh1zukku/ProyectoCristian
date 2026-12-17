"""Historia clínica: una consulta por visita, con su examen por sistemas."""

from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Numeric, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from docvet.db.base import Base
from docvet.db.mixins import AnuladoMixin, AuditoriaMixin, TimestampMixin, check_anulacion
from docvet.models.paciente import Paciente
from docvet.models.usuario import Usuario

CK_CONSULTA_CONTROL = "ck_consulta_control_posterior"
CK_CONSULTA_MEDICIONES = "ck_consulta_mediciones_positivas"
CK_CONSULTA_ANULACION = "ck_consulta_anulacion_consistente"
CK_SISTEMA_HALLAZGOS = "ck_consulta_sistema_anormal_con_hallazgos"


class SistemaCorporal(StrEnum):
    """Catálogo fijo del examen por sistemas, en el orden en que se muestra."""

    TEGUMENTARIO = "tegumentario"
    OJOS = "ojos"
    OIDOS = "oidos"
    BOCA_DIENTES = "boca_dientes"
    LINFONODULOS = "linfonodulos"
    CARDIOVASCULAR = "cardiovascular"
    RESPIRATORIO = "respiratorio"
    DIGESTIVO = "digestivo"
    URINARIO = "urinario"
    REPRODUCTOR = "reproductor"
    MUSCULOESQUELETICO = "musculoesqueletico"
    NERVIOSO = "nervioso"

    @property
    def etiqueta(self) -> str:
        return _ETIQUETAS[self]


_ETIQUETAS = {
    SistemaCorporal.TEGUMENTARIO: "Tegumentario",
    SistemaCorporal.OJOS: "Ojos",
    SistemaCorporal.OIDOS: "Oídos",
    SistemaCorporal.BOCA_DIENTES: "Boca y dientes",
    SistemaCorporal.LINFONODULOS: "Linfonódulos",
    SistemaCorporal.CARDIOVASCULAR: "Cardiovascular",
    SistemaCorporal.RESPIRATORIO: "Respiratorio",
    SistemaCorporal.DIGESTIVO: "Digestivo",
    SistemaCorporal.URINARIO: "Urinario",
    SistemaCorporal.REPRODUCTOR: "Reproductor",
    SistemaCorporal.MUSCULOESQUELETICO: "Musculoesquelético",
    SistemaCorporal.NERVIOSO: "Nervioso",
}

_ORDEN = {sistema: posicion for posicion, sistema in enumerate(SistemaCorporal)}


class EstadoSistema(StrEnum):
    NORMAL = "normal"
    ANORMAL = "anormal"
    NO_EVALUADO = "no_evaluado"


def _enum_texto(enum: type[StrEnum], nombre: str) -> Enum:
    return Enum(
        enum,
        native_enum=False,
        create_constraint=True,
        length=20,
        name=nombre,
        values_callable=lambda miembros: [miembro.value for miembro in miembros],
    )


class Consulta(TimestampMixin, AuditoriaMixin, AnuladoMixin, Base):
    __tablename__ = "consulta"
    __table_args__ = (
        CheckConstraint(
            "fecha_control IS NULL OR fecha_control > fecha_consulta", name="control_posterior"
        ),
        CheckConstraint(
            "(peso_kg IS NULL OR peso_kg > 0)"
            " AND (temperatura_c IS NULL OR temperatura_c > 0)"
            " AND (frecuencia_cardiaca IS NULL OR frecuencia_cardiaca > 0)"
            " AND (frecuencia_respiratoria IS NULL OR frecuencia_respiratoria > 0)"
            " AND (tllc_seg IS NULL OR tllc_seg >= 0)",
            name="mediciones_positivas",
        ),
        check_anulacion(),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("paciente.id"), index=True)
    fecha_consulta: Mapped[date]
    veterinario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    # Control de ediciones simultáneas: aumenta en cada edición y anulación.
    version: Mapped[int] = mapped_column(default=1, server_default="1")

    # Anamnesis
    motivo_consulta: Mapped[str] = mapped_column(Text)
    historia: Mapped[str | None] = mapped_column(Text)
    relato_propietario: Mapped[str | None] = mapped_column(Text)

    # Examen físico
    peso_kg: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    temperatura_c: Mapped[Decimal | None] = mapped_column(Numeric(4, 1))
    frecuencia_cardiaca: Mapped[int | None]
    frecuencia_respiratoria: Mapped[int | None]
    tllc_seg: Mapped[Decimal | None] = mapped_column(Numeric(3, 1))
    mucosas: Mapped[str | None] = mapped_column(String(120))

    # Evaluación
    diagnosticos_diferenciales: Mapped[str | None] = mapped_column(Text)
    diagnostico_provisorio: Mapped[str | None] = mapped_column(Text)
    diagnostico_final: Mapped[str | None] = mapped_column(Text)

    # Plan
    plan_diagnostico: Mapped[str | None] = mapped_column(Text)
    plan_terapeutico: Mapped[str | None] = mapped_column(Text)
    pronostico: Mapped[str | None] = mapped_column(Text)
    indicaciones_propietario: Mapped[str | None] = mapped_column(Text)
    fecha_control: Mapped[date | None]
    # En la base es falso: lo cargado antes de esta función no genera avisos.
    enviar_recordatorio: Mapped[bool] = mapped_column(default=True, server_default=false())

    paciente: Mapped[Paciente] = relationship()
    veterinario: Mapped[Usuario] = relationship(foreign_keys=[veterinario_id])
    sistemas: Mapped[list["ConsultaSistema"]] = relationship(
        back_populates="consulta", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def sistemas_en_orden(self) -> list["ConsultaSistema"]:
        return sorted(self.sistemas, key=lambda fila: _ORDEN[fila.sistema])

    def __repr__(self) -> str:
        return f"Consulta(id={self.id!r}, fecha_consulta={self.fecha_consulta!r})"


class ConsultaSistema(Base):
    """Estado de un sistema en una consulta. Se crea, edita y anula con su consulta."""

    __tablename__ = "consulta_sistema"
    __table_args__ = (
        CheckConstraint(
            "estado <> 'anormal' OR hallazgos IS NOT NULL", name="anormal_con_hallazgos"
        ),
    )

    consulta_id: Mapped[int] = mapped_column(ForeignKey("consulta.id"), primary_key=True)
    sistema: Mapped[SistemaCorporal] = mapped_column(
        _enum_texto(SistemaCorporal, "sistema_corporal_valido"), primary_key=True
    )
    estado: Mapped[EstadoSistema] = mapped_column(
        _enum_texto(EstadoSistema, "estado_sistema_valido")
    )
    hallazgos: Mapped[str | None] = mapped_column(Text)

    consulta: Mapped[Consulta] = relationship(back_populates="sistemas")

    def __repr__(self) -> str:
        return f"ConsultaSistema(sistema={self.sistema!r}, estado={self.estado!r})"
