from sqlalchemy.orm import Session

from docvet.errores import PermisoDenegado
from docvet.models.usuario import Usuario


def actor_vigente(session: Session, actor: Usuario) -> Usuario:
    """Vuelve a leer el usuario de la BD antes de chequear sus permisos.

    La interfaz conserva el usuario que inició sesión; si el propietario lo da
    de baja o le cambia los permisos desde otra PC, el cambio rige de inmediato.
    """
    vigente = session.get(Usuario, actor.id, populate_existing=True)
    if vigente is None:
        raise PermisoDenegado("El usuario ya no existe.")
    return vigente
