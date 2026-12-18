from collections.abc import Iterator
from datetime import UTC, datetime

import psycopg
import pytest
from alembic import command
from sqlalchemy import create_engine, text

from docvet.db.migraciones import (
    EstadoBase,
    configuracion_alembic,
    estado_de_la_base,
    revision_actual,
)
from docvet.errores import ErrorDeArranque, ErrorDeRespaldo
from docvet.respaldo.archivo import leer_manifiesto, nombre_copia
from docvet.respaldo.arranque import MENSAJE_ACTUALIZAR, preparar_base
from tests.conftest import crear_base_aparte

AHORA = datetime(2026, 12, 18, 10, 30, tzinfo=UTC)
REVISION_ANTERIOR = "70a10077b74c"


def _estado(url: str) -> tuple[EstadoBase, str | None]:
    engine = create_engine(url)
    try:
        with engine.connect() as conexion:
            return estado_de_la_base(conexion), revision_actual(conexion)
    finally:
        engine.dispose()


def _no_llamar():
    raise AssertionError("no debía buscar las herramientas")


@pytest.fixture
def base_vacia_url(test_database_url: str) -> Iterator[str]:
    with crear_base_aparte(test_database_url, "docvet_arranque_test") as (_, url):
        yield url


@pytest.fixture
def base_vieja_url(base_vacia_url: str) -> str:
    command.upgrade(configuracion_alembic(base_vacia_url), REVISION_ANTERIOR)
    return base_vacia_url


@pytest.fixture
def base_nueva_url(base_vacia_url: str) -> str:
    command.upgrade(configuracion_alembic(base_vacia_url), "head")
    engine = create_engine(base_vacia_url)
    with engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num = 'ffffffffffff'"))
    engine.dispose()
    return base_vacia_url


def test_base_vacia_se_migra_sin_avisar(base_vacia_url, tmp_path):
    avisos: list[str] = []
    estado = preparar_base(base_vacia_url, _no_llamar, tmp_path, avisar=avisos.append, ahora=AHORA)
    assert estado is EstadoBase.VACIA and avisos == []
    assert _estado(base_vacia_url)[0] is EstadoBase.AL_DIA
    assert list(tmp_path.iterdir()) == []


def test_base_al_dia_no_hace_nada(base_vacia_url, tmp_path):
    command.upgrade(configuracion_alembic(base_vacia_url), "head")
    avisos: list[str] = []
    estado = preparar_base(base_vacia_url, _no_llamar, tmp_path, avisar=avisos.append, ahora=AHORA)
    assert estado is EstadoBase.AL_DIA and avisos == []
    assert list(tmp_path.iterdir()) == []


def test_base_vieja_copia_antes_de_migrar(base_vieja_url, herramientas_pg, tmp_path):
    avisos: list[str] = []
    estado = preparar_base(
        base_vieja_url, lambda: herramientas_pg, tmp_path, avisar=avisos.append, ahora=AHORA
    )
    assert estado is EstadoBase.VIEJA
    [copia] = tmp_path.glob("antes-de-actualizar-*.zip")
    assert leer_manifiesto(copia).revision == REVISION_ANTERIOR
    assert avisos == [MENSAJE_ACTUALIZAR]
    assert _estado(base_vieja_url)[0] is EstadoBase.AL_DIA


def test_si_la_copia_falla_no_migra(base_vieja_url, tmp_path):
    def sin_herramientas():
        raise ErrorDeRespaldo("No se encontraron las herramientas")

    with pytest.raises(ErrorDeArranque, match="no se modificó") as info:
        preparar_base(
            base_vieja_url, sin_herramientas, tmp_path, avisar=lambda _: None, ahora=AHORA
        )
    assert "No se encontraron las herramientas" in str(info.value)
    assert _estado(base_vieja_url) == (EstadoBase.VIEJA, REVISION_ANTERIOR)


def test_si_la_migracion_falla_avisa_donde_quedo_la_copia(
    base_vieja_url, herramientas_pg, tmp_path, monkeypatch
):
    def falla(_url):
        raise RuntimeError("boom")

    monkeypatch.setattr("docvet.respaldo.arranque.actualizar_a_head", falla)
    with pytest.raises(ErrorDeArranque, match="No se pudo actualizar la base") as info:
        preparar_base(
            base_vieja_url, lambda: herramientas_pg, tmp_path, avisar=lambda _: None, ahora=AHORA
        )
    [copia] = tmp_path.glob("antes-de-actualizar-*.zip")
    assert str(copia) in str(info.value)


def test_base_mas_nueva_no_abre(base_nueva_url, tmp_path):
    with pytest.raises(ErrorDeArranque, match="más viejo"):
        preparar_base(base_nueva_url, _no_llamar, tmp_path, avisar=lambda _: None, ahora=AHORA)
    assert _estado(base_nueva_url)[1] == "ffffffffffff"


def test_conserva_las_ultimas_5_copias_de_actualizacion(base_vieja_url, herramientas_pg, tmp_path):
    previas = [tmp_path / f"antes-de-actualizar-2026-12-1{d}-0900-abc.zip" for d in range(1, 6)]
    for previa in previas:
        previa.write_bytes(b"x")
    ajena = tmp_path / "antes-de-restaurar-2026-12-01-0900-abc.zip"
    ajena.write_bytes(b"x")
    preparar_base(
        base_vieja_url, lambda: herramientas_pg, tmp_path, avisar=lambda _: None, ahora=AHORA
    )
    quedan = sorted(p.name for p in tmp_path.glob("antes-de-actualizar-*.zip"))
    assert len(quedan) == 5
    assert previas[0].name not in quedan  # la más vieja se descartó
    assert all(p.name in quedan for p in previas[1:])
    assert ajena.exists()  # solo se podan las copias de actualización


def test_dos_copias_en_el_mismo_minuto_no_se_pisan(base_vieja_url, herramientas_pg, tmp_path):
    existente = tmp_path / nombre_copia("antes-de-actualizar", AHORA, REVISION_ANTERIOR)
    existente.write_bytes(b"copia anterior")
    preparar_base(
        base_vieja_url, lambda: herramientas_pg, tmp_path, avisar=lambda _: None, ahora=AHORA
    )
    assert existente.read_bytes() == b"copia anterior"
    assert len(list(tmp_path.glob("antes-de-actualizar-*.zip"))) == 2


def test_otro_arranque_espera_el_bloqueo(base_vacia_url, tmp_path):
    import threading

    import psycopg

    from docvet.respaldo.archivo import url_libpq
    from docvet.respaldo.arranque import _BLOQUEO_MIGRACION

    resultado: list[EstadoBase] = []
    with psycopg.connect(url_libpq(base_vacia_url), autocommit=True) as con:
        con.execute("SELECT pg_advisory_lock(%s)", (_BLOQUEO_MIGRACION,))
        hilo = threading.Thread(
            target=lambda: resultado.append(
                preparar_base(
                    base_vacia_url, _no_llamar, tmp_path, avisar=lambda _: None, ahora=AHORA
                )
            )
        )
        hilo.start()
        hilo.join(1.0)
        assert hilo.is_alive() and resultado == []  # espera mientras otro tiene el bloqueo
        con.execute("SELECT pg_advisory_unlock(%s)", (_BLOQUEO_MIGRACION,))
    hilo.join(30)
    assert resultado == [EstadoBase.VACIA]


def test_si_rotar_las_copias_falla_igual_migra(
    base_vieja_url, herramientas_pg, tmp_path, monkeypatch, caplog
):
    def sin_permiso(*_args):
        raise PermissionError("sin permiso para borrar")

    monkeypatch.setattr("docvet.respaldo.arranque.conservar_ultimas", sin_permiso)
    preparar_base(
        base_vieja_url, lambda: herramientas_pg, tmp_path, avisar=lambda _: None, ahora=AHORA
    )
    assert _estado(base_vieja_url)[0] is EstadoBase.AL_DIA
    assert "sin permiso para borrar" in caplog.text


def test_si_migrar_una_base_vacia_falla_lo_explica(base_vacia_url, tmp_path, monkeypatch):
    def falla(_url):
        raise RuntimeError("boom")

    monkeypatch.setattr("docvet.respaldo.arranque.actualizar_a_head", falla)
    with pytest.raises(ErrorDeArranque, match="No se pudieron crear las tablas") as info:
        preparar_base(base_vacia_url, _no_llamar, tmp_path, avisar=lambda _: None, ahora=AHORA)
    assert "boom" in str(info.value)


def test_si_la_conexion_del_bloqueo_se_cae_se_ve_el_error_de_arranque(
    base_vieja_url, tmp_path, monkeypatch
):
    def sin_herramientas():
        raise ErrorDeRespaldo("No se encontraron las herramientas")

    def cae_la_conexion(*_args, **_kwargs):
        raise psycopg.OperationalError("conexión perdida")

    original = psycopg.Connection.execute

    def execute(self, query, *args, **kwargs):
        if "pg_advisory_unlock" in str(query):
            return cae_la_conexion()
        return original(self, query, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "execute", execute)
    with pytest.raises(ErrorDeArranque, match="no se modificó"):
        preparar_base(
            base_vieja_url, sin_herramientas, tmp_path, avisar=lambda _: None, ahora=AHORA
        )
