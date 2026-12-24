from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from docvet.db.restricciones import restriccion_violada
from docvet.models.cliente import Cliente
from docvet.models.whatsapp import UQ_AVISO_CLIENTE_FECHA, AvisoWhatsapp


def test_aviso_whatsapp_unico_por_cliente_y_fecha(db_session: Session) -> None:
    cliente = Cliente(nombre="María", apellido="Pérez")
    db_session.add(cliente)
    db_session.flush()
    db_session.add(AvisoWhatsapp(cliente_id=cliente.id, fecha=date(2026, 12, 24), enviado=True))
    db_session.flush()
    db_session.add(AvisoWhatsapp(cliente_id=cliente.id, fecha=date(2026, 12, 24)))

    with pytest.raises(IntegrityError) as error:
        db_session.flush()

    assert restriccion_violada(error.value) == UQ_AVISO_CLIENTE_FECHA
