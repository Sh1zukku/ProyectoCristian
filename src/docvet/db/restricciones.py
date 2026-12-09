from sqlalchemy.exc import IntegrityError


def restriccion_violada(error: IntegrityError) -> str | None:
    """Nombre de la restricción de PostgreSQL que causó el error, si se conoce."""
    diag = getattr(error.orig, "diag", None)
    return getattr(diag, "constraint_name", None)
