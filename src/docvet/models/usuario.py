from typing import Any

from sqlalchemy import Dialect, ForeignKey, Index, String, TypeDecorator, false, text, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from docvet.auth.permisos import Permiso, PermisoDesconocido
from docvet.db.base import Base
from docvet.db.mixins import AuditoriaMixin, TimestampMixin

UQ_USERNAME = "uq_usuario_username"
UQ_UNICO_PROPIETARIO = "uq_usuario_unico_propietario"


class TipoPermiso(TypeDecorator[Permiso | PermisoDesconocido]):
    """Guarda el permiso como texto.

    - Al escribir solo acepta permisos válidos (o desconocidos ya leídos de la BD).
    - Al leer, un valor que esta versión no conoce se devuelve como
      PermisoDesconocido en lugar de fallar.
    """

    impl = String(50)
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Dialect) -> str | None:
        if value is None or isinstance(value, PermisoDesconocido):
            return value
        return Permiso(value).value

    def process_result_value(
        self, value: str | None, dialect: Dialect
    ) -> Permiso | PermisoDesconocido | None:
        if value is None:
            return None
        try:
            return Permiso(value)
        except ValueError:
            return PermisoDesconocido(value)


class Usuario(TimestampMixin, AuditoriaMixin, Base):
    __tablename__ = "usuario"
    __table_args__ = (
        # A lo sumo un propietario (evita dos "primeros arranques" simultáneos).
        Index(
            UQ_UNICO_PROPIETARIO,
            "es_propietario",
            unique=True,
            postgresql_where=text("es_propietario"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Hash de la clave de recuperación (solo el propietario la tiene).
    clave_recuperacion_hash: Mapped[str | None] = mapped_column(String(255))
    es_propietario: Mapped[bool] = mapped_column(default=False, server_default="false")
    activo: Mapped[bool] = mapped_column(default=True, server_default=true())
    # Se puede elegir como veterinario de una consulta.
    es_veterinario: Mapped[bool] = mapped_column(default=False, server_default=false())
    matricula: Mapped[str | None] = mapped_column(String(30))

    permisos: Mapped[list["PermisoUsuario"]] = relationship(
        back_populates="usuario",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="PermisoUsuario.permiso",
        foreign_keys="PermisoUsuario.usuario_id",
    )

    def __repr__(self) -> str:
        return f"Usuario(id={self.id!r}, username={self.username!r})"


class PermisoUsuario(TimestampMixin, AuditoriaMixin, Base):
    __tablename__ = "permiso_usuario"

    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuario.id"), primary_key=True)
    # Texto (no enum nativo de PostgreSQL): agregar permisos en etapas futuras
    # (stock, ventas) no requiere migrar el tipo.
    permiso: Mapped[Permiso | PermisoDesconocido] = mapped_column(TipoPermiso(), primary_key=True)

    usuario: Mapped[Usuario] = relationship(back_populates="permisos", foreign_keys=[usuario_id])
