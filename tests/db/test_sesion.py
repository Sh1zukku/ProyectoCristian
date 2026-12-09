from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from docvet.db.sesion import crear_fabrica_de_sesiones


def test_el_engine_se_conecta_a_postgresql(engine: Engine) -> None:
    with engine.connect() as conexion:
        assert conexion.execute(text("SELECT 1")).scalar_one() == 1
        assert conexion.dialect.name == "postgresql"


def test_la_fabrica_crea_sesiones_ligadas_al_engine(engine: Engine) -> None:
    fabrica = crear_fabrica_de_sesiones(engine)

    with fabrica() as session:
        assert session.get_bind() is engine
        assert session.execute(text("SELECT 1")).scalar_one() == 1


def test_las_sesiones_no_expiran_los_objetos_al_hacer_commit(engine: Engine) -> None:
    # La interfaz sigue mostrando los datos después de guardar sin volver a consultar.
    fabrica = crear_fabrica_de_sesiones(engine)

    with fabrica() as session:
        assert session.expire_on_commit is False


def test_db_session_usa_la_base_de_test(db_session: Session) -> None:
    nombre = db_session.execute(text("SELECT current_database()")).scalar_one()

    assert nombre.endswith("_test")


def test_lo_hecho_en_db_session_no_se_ve_desde_otra_conexion(
    db_session: Session, engine: Engine
) -> None:
    db_session.execute(text("CREATE TABLE prueba_rollback (id integer)"))
    db_session.commit()  # en el fixture es un savepoint, no un commit real

    with engine.connect() as otra:
        existe = otra.execute(text("SELECT to_regclass('public.prueba_rollback')")).scalar()

    assert existe is None
