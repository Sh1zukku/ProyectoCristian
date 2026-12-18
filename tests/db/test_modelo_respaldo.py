import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.db.restricciones import restriccion_violada
from docvet.models.respaldo import CK_CONFIG_RESPALDO_UNA_FILA, ConfigRespaldo


def test_por_defecto_esta_activa_y_sin_copias(db_session: Session) -> None:
    db_session.add(ConfigRespaldo(id=1))
    db_session.flush()
    db_session.expire_all()

    config = db_session.get_one(ConfigRespaldo, 1)

    assert config.activo is True
    assert (config.ultima_copia, config.ultimo_intento) == (None, None)
    assert (config.ultimo_error, config.ultimo_archivo) == (None, None)
    assert config.created_at is not None


def test_una_sola_fila(db_session: Session) -> None:
    db_session.add(ConfigRespaldo(id=2))

    with pytest.raises(IntegrityError) as error:
        db_session.flush()

    assert restriccion_violada(error.value) == CK_CONFIG_RESPALDO_UNA_FILA
