from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def crear_engine(database_url: str) -> Engine:
    # pool_pre_ping recupera la conexión si el servidor se reinició
    # (útil cuando PostgreSQL pase a un servidor en red).
    # hide_parameters: los errores van al log y no tienen que llevar datos de clientes.
    return create_engine(database_url, pool_pre_ping=True, hide_parameters=True)


def crear_fabrica_de_sesiones(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
