import sys
from datetime import date
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text

import docvet.models  # noqa: F401  (registra las tablas en Base.metadata)
from docvet.db.base import Base
from docvet.db.migraciones import (
    EstadoBase,
    configuracion_alembic,
    estado_de_la_base,
    revision_actual,
    revision_conocida,
    revision_del_programa,
)

RAIZ_DEL_REPO = Path(__file__).resolve().parents[2]


def test_las_migraciones_dejan_el_esquema_igual_a_los_modelos(engine: Engine) -> None:
    # Si falla, falta generar una migración: uv run alembic revision --autogenerate
    with engine.connect() as conexion:
        diferencias = compare_metadata(MigrationContext.configure(conexion), Base.metadata)

    assert diferencias == []


def test_las_migraciones_se_pueden_revertir_y_volver_a_aplicar(
    engine: Engine, test_database_url: str
) -> None:
    config = configuracion_alembic(test_database_url)

    try:
        command.downgrade(config, "base")
        with engine.connect() as conexion:
            tablas_tras_revertir = set(inspect(conexion).get_table_names()) - {"alembic_version"}
    finally:
        # Siempre volver a head: el resto de los tests usa esta misma base.
        command.upgrade(config, "head")
    with engine.connect() as conexion:
        tablas_tras_aplicar = set(inspect(conexion).get_table_names())

    assert tablas_tras_revertir == set()
    assert set(Base.metadata.tables) <= tablas_tras_aplicar


def test_las_migraciones_tienen_una_sola_cabeza(test_database_url: str) -> None:
    scripts = ScriptDirectory.from_config(configuracion_alembic(test_database_url))

    assert len(scripts.get_heads()) <= 1


def test_la_configuracion_de_alembic_usa_la_url_indicada() -> None:
    url = "postgresql+psycopg://u:p@servidor:5432/docvet_test"

    config = configuracion_alembic(url)

    assert config.get_main_option("sqlalchemy.url") == url


def test_la_metadata_usa_nombres_de_restricciones_estables() -> None:
    # Alembic necesita nombres explícitos para poder borrar o renombrar restricciones.
    convencion = Base.metadata.naming_convention

    assert {"pk", "fk", "uq", "ix", "ck"} <= set(convencion)


def test_base_sin_tablas_esta_vacia(base_aparte: Engine) -> None:
    with base_aparte.connect() as c:
        assert estado_de_la_base(c) is EstadoBase.VACIA
        assert revision_actual(c) is None


def test_base_migrada_esta_al_dia(engine: Engine) -> None:
    with engine.connect() as c:
        assert estado_de_la_base(c) is EstadoBase.AL_DIA
        assert revision_actual(c) == revision_del_programa()


def test_base_en_una_revision_anterior_esta_vieja(base_aparte: Engine, url_aparte: str) -> None:
    command.upgrade(configuracion_alembic(url_aparte), "70a10077b74c")
    with base_aparte.connect() as c:
        assert estado_de_la_base(c) is EstadoBase.VIEJA
        assert revision_actual(c) == "70a10077b74c"


def test_revision_desconocida_es_nueva(base_aparte: Engine, url_aparte: str) -> None:
    command.upgrade(configuracion_alembic(url_aparte), "head")
    with base_aparte.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = 'ffffffffffff'"))
    with base_aparte.connect() as c:
        assert estado_de_la_base(c) is EstadoBase.NUEVA


def test_revision_conocida() -> None:
    assert revision_conocida(revision_del_programa())
    assert not revision_conocida("ffffffffffff")


def test_empaquetado_encuentra_las_migraciones_en_meipass(monkeypatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(RAIZ_DEL_REPO), raising=False)
    config = configuracion_alembic("postgresql+psycopg://x")
    assert config.config_file_name is None
    assert Path(config.get_main_option("script_location")) == RAIZ_DEL_REPO / "migrations"


def test_migracion_marca_los_canales_de_clientes_con_recordatorios_vigentes(
    base_aparte: Engine, url_aparte: str
) -> None:
    config = configuracion_alembic(url_aparte)
    command.upgrade(config, "94ff891aae2b")
    with base_aparte.begin() as c:
        c.execute(
            text(
                "INSERT INTO usuario (id, username, nombre, password_hash) "
                "VALUES (1, 'vet', 'Vet', 'x')"
            )
        )
        for id_, nombre in [(1, "a"), (2, "b"), (3, "c"), (4, "d")]:
            c.execute(
                text("INSERT INTO cliente (id, nombre, apellido) VALUES (:i, :n, 'Pérez')"),
                {"i": id_, "n": nombre},
            )
        for id_ in (1, 2, 3):
            c.execute(
                text(
                    "INSERT INTO paciente (id, cliente_id, nombre, especie) "
                    "VALUES (:i, :i, 'Tom', 'Felino')"
                ),
                {"i": id_},
            )
        # (a) vacuna con aviso y próxima dosis mañana.
        c.execute(
            text(
                "INSERT INTO vacuna (paciente_id, nombre_comercial, fecha_aplicacion, "
                "fecha_proxima_dosis, enviar_recordatorio) "
                "VALUES (1, 'V', CURRENT_DATE - 30, CURRENT_DATE + 1, true)"
            )
        )
        # (b) consulta con control ayer.
        c.execute(
            text(
                "INSERT INTO consulta (paciente_id, fecha_consulta, veterinario_id, "
                "motivo_consulta, fecha_control, enviar_recordatorio) "
                "VALUES (2, CURRENT_DATE - 30, 1, 'm', CURRENT_DATE - 1, true)"
            )
        )
        # (c) desparasitación anulada para mañana.
        c.execute(
            text(
                "INSERT INTO desparasitacion (paciente_id, tipo, marca_comercial, "
                "principio_activo, fecha_administracion, dosis, fecha_proximo_tratamiento, "
                "enviar_recordatorio, anulado, motivo_anulacion, anulado_at) "
                "VALUES (3, 'interna', 'M', 'P', CURRENT_DATE - 30, '1', CURRENT_DATE + 1, "
                "true, true, 'error', now())"
            )
        )

    command.upgrade(config, "head")

    with base_aparte.connect() as c:
        filas = c.execute(
            text(
                "SELECT nombre, recordatorios_por_correo, recordatorios_por_whatsapp, "
                "telefono_internacional, telefono_alternativo_internacional "
                "FROM cliente ORDER BY id"
            )
        ).all()
    assert [tuple(fila) for fila in filas] == [
        ("a", True, True, False, False),
        ("b", False, False, False, False),
        ("c", False, False, False, False),
        ("d", False, False, False, False),
    ]


def test_migracion_usa_el_dia_local_y_no_el_de_la_zona_de_postgresql(
    base_aparte: Engine, url_aparte: str, monkeypatch
) -> None:
    """Un control para hoy conserva el consentimiento aunque PostgreSQL ya esté en mañana."""
    config = configuracion_alembic(url_aparte)
    command.upgrade(config, "94ff891aae2b")
    with base_aparte.begin() as c:
        c.execute(text("INSERT INTO cliente (id, nombre, apellido) VALUES (1, 'a', 'Pérez')"))
        c.execute(
            text("INSERT INTO paciente (id, cliente_id, nombre, especie) VALUES (1, 1, 'T', 'F')")
        )
        c.execute(
            text(
                "INSERT INTO vacuna (paciente_id, nombre_comercial, fecha_aplicacion, "
                "fecha_proxima_dosis, enviar_recordatorio) "
                "VALUES (1, 'V', :ayer, :hoy, true)"
            ),
            {"ayer": date.fromordinal(date.today().toordinal() - 30), "hoy": date.today()},
        )
    monkeypatch.setenv("PGTZ", "Pacific/Kiritimati")  # UTC+14: su CURRENT_DATE va adelantado

    command.upgrade(config, "head")

    with base_aparte.connect() as c:
        assert c.execute(text("SELECT recordatorios_por_whatsapp FROM cliente")).scalar() is True
