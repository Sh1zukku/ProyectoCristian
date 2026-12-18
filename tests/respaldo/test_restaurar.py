import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import pytest
from alembic import command
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from docvet.db.migraciones import (
    EstadoBase,
    actualizar_a_head,
    configuracion_alembic,
    estado_de_la_base,
)
from docvet.errores import ErrorDeRespaldo
from docvet.models.cliente import Cliente
from docvet.models.estudios import EstudioAdjunto
from docvet.models.usuario import Usuario
from docvet.respaldo import restaurar as modulo_restaurar
from docvet.respaldo.archivo import TipoCopia, generar_copia, leer_manifiesto, ruta_libre
from docvet.respaldo.restaurar import restaurar
from docvet.services.adjuntos import agregar_adjunto, leer_contenido_adjunto
from docvet.services.autenticacion import crear_propietario_inicial
from docvet.services.esquemas import NuevoUsuario
from tests.conftest import crear_base_aparte
from tests.respaldo.conftest import CONTENIDO_DE_PRUEBA, MAX_BYTES

AHORA = datetime(2026, 12, 18, 10, 30, tzinfo=UTC)
REVISION_ANTERIOR = "70a10077b74c"


class Destino(NamedTuple):
    url: str
    engine: Engine


@pytest.fixture
def destino(test_database_url, engine):
    with crear_base_aparte(test_database_url, "docvet_restauracion_test") as (base, url):
        yield Destino(url, base)


@pytest.fixture
def destino_con_datos(destino):
    actualizar_a_head(destino.url)
    with Session(destino.engine) as session:
        crear_propietario_inicial(
            session, NuevoUsuario(username="otro", nombre="Otro", clave="clave-otro-1")
        )
        session.commit()
    return destino


@pytest.fixture
def copia_drive(base_con_datos, herramientas_pg, tmp_path_factory):
    ruta = tmp_path_factory.mktemp("copias") / "drive.zip"
    generar_copia(base_con_datos.url, herramientas_pg, ruta, TipoCopia.SIN_ADJUNTOS)
    return ruta


@pytest.fixture
def copia_completa(base_con_datos, herramientas_pg, tmp_path_factory):
    ruta = tmp_path_factory.mktemp("copias") / "completa.zip"
    generar_copia(base_con_datos.url, herramientas_pg, ruta, TipoCopia.COMPLETA)
    return ruta


@pytest.fixture
def copia_drive_con_revision_desconocida(copia_drive, tmp_path):
    nueva = tmp_path / "nueva.zip"
    with zipfile.ZipFile(copia_drive) as origen, zipfile.ZipFile(nueva, "w") as salida:
        for item in origen.infolist():
            datos = origen.read(item.filename)
            if item.filename == "manifiesto.json":
                manifiesto = json.loads(datos)
                manifiesto["revision"] = "ffffffffffff"
                datos = json.dumps(manifiesto).encode()
            salida.writestr(item.filename, datos)
    return nueva


@pytest.fixture
def copia_en_revision_anterior(test_database_url, engine, herramientas_pg, tmp_path):
    with crear_base_aparte(test_database_url, "docvet_vieja_test") as (_base, url):
        command.upgrade(configuracion_alembic(url), REVISION_ANTERIOR)
        ruta = tmp_path / "vieja.zip"
        generar_copia(url, herramientas_pg, ruta, TipoCopia.SIN_ADJUNTOS)
    return ruta


def _restaurar(destino, herramientas_pg, archivo, tmp_path, **kwargs):
    return restaurar(
        destino.url,
        herramientas_pg,
        archivo,
        carpeta_respaldos=tmp_path / "respaldos",
        ahora=AHORA,
        **kwargs,
    )


def test_restaurar_copia_de_drive_en_base_vacia(copia_drive, destino, herramientas_pg, tmp_path):
    _restaurar(destino, herramientas_pg, copia_drive, tmp_path)
    with Session(destino.engine) as s:
        adjuntos = s.scalars(select(EstudioAdjunto).order_by(EstudioAdjunto.id)).all()
        assert len(adjuntos) == 2
        assert all(a.eliminado and a.anulado and a.contenido is None for a in adjuntos)
        assert (
            adjuntos[0].motivo_eliminacion
            == "No incluido en la copia de seguridad (restaurada el 18/12/2026)"
        )
        assert adjuntos[0].eliminado_at == AHORA
        propietario = s.scalar(select(Usuario.id).where(Usuario.es_propietario))
        assert adjuntos[0].eliminado_by == propietario
        assert adjuntos[0].anulado_by == propietario
        assert adjuntos[0].motivo_anulacion and adjuntos[0].anulado_at == AHORA
        assert s.scalar(select(func.count()).select_from(Cliente)) == 1


def test_restaurar_respeta_adjuntos_ya_eliminados(
    copia_drive, destino, herramientas_pg, tmp_path, base_con_datos
):
    _restaurar(destino, herramientas_pg, copia_drive, tmp_path)
    with Session(destino.engine) as s:
        viejo = s.scalars(
            select(EstudioAdjunto).where(EstudioAdjunto.nombre_archivo == "viejo.pdf")
        ).one()
        assert viejo.motivo_eliminacion == "Pedido del cliente"
        assert viejo.motivo_anulacion == "Es de otro paciente"
        assert viejo.eliminado_by == base_con_datos.propietario_id
        assert viejo.anulado_by == base_con_datos.propietario_id
        assert viejo.eliminado_at != AHORA and viejo.anulado_at != AHORA
        informe = s.scalars(
            select(EstudioAdjunto).where(EstudioAdjunto.nombre_archivo == "informe.pdf")
        ).one()
        assert informe.motivo_eliminacion.startswith("No incluido")


def test_despues_de_restaurar_se_pueden_agregar_adjuntos(
    copia_drive, destino, herramientas_pg, tmp_path
):
    _restaurar(destino, herramientas_pg, copia_drive, tmp_path)
    with Session(destino.engine) as s:
        actor = s.scalars(select(Usuario).where(Usuario.es_propietario)).one()
        estudio_id = s.scalar(select(EstudioAdjunto.estudio_id).limit(1))
        maximo = s.scalar(select(func.max(EstudioAdjunto.id)))
        # El mismo archivo que ya estaba (ahora anulado) se puede volver a subir.
        nuevo = agregar_adjunto(
            s, actor, estudio_id, "informe.pdf", CONTENIDO_DE_PRUEBA, max_bytes=MAX_BYTES
        )
        s.commit()
        assert nuevo.id > maximo


def test_restaurar_copia_completa_trae_los_archivos(
    copia_completa, destino, herramientas_pg, tmp_path
):
    _restaurar(destino, herramientas_pg, copia_completa, tmp_path)
    with Session(destino.engine) as s:
        actor = s.scalars(select(Usuario).where(Usuario.es_propietario)).one()
        informe = s.scalars(
            select(EstudioAdjunto).where(EstudioAdjunto.nombre_archivo == "informe.pdf")
        ).one()
        assert not informe.eliminado and not informe.anulado
        assert leer_contenido_adjunto(s, actor, informe.id) == CONTENIDO_DE_PRUEBA


def test_rechaza_una_base_con_datos(copia_drive, destino_con_datos, herramientas_pg, tmp_path):
    with pytest.raises(ErrorDeRespaldo, match="--reemplazar"):
        _restaurar(destino_con_datos, herramientas_pg, copia_drive, tmp_path)
    with Session(destino_con_datos.engine) as s:
        assert s.scalar(select(func.count()).select_from(Usuario)) == 1
        assert s.scalar(select(Usuario.username)) == "otro"


def test_reemplazar_hace_antes_una_copia_completa(
    copia_drive, destino_con_datos, herramientas_pg, tmp_path
):
    _restaurar(destino_con_datos, herramientas_pg, copia_drive, tmp_path, reemplazar=True)
    [previa] = (tmp_path / "respaldos").glob("antes-de-restaurar-*.zip")
    assert leer_manifiesto(previa).tipo is TipoCopia.COMPLETA
    with Session(destino_con_datos.engine) as s:
        assert s.scalar(select(Usuario.username)) == "dueno"


def test_rechaza_una_copia_mas_nueva_que_el_programa(
    copia_drive_con_revision_desconocida, destino, herramientas_pg, tmp_path
):
    with pytest.raises(ErrorDeRespaldo, match="más nueva"):
        _restaurar(destino, herramientas_pg, copia_drive_con_revision_desconocida, tmp_path)
    with destino.engine.connect() as con:
        assert con.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")) == 0


def test_una_copia_vieja_queda_migrada(
    copia_en_revision_anterior, destino, herramientas_pg, tmp_path
):
    m = _restaurar(destino, herramientas_pg, copia_en_revision_anterior, tmp_path)
    assert m.revision == REVISION_ANTERIOR
    with destino.engine.connect() as con:
        assert estado_de_la_base(con) is EstadoBase.AL_DIA


def test_rechaza_un_archivo_que_no_es_una_copia(destino, herramientas_pg, tmp_path):
    ajeno = Path(tmp_path / "ajeno.zip")
    ajeno.write_bytes(b"no es un zip")
    with pytest.raises(ErrorDeRespaldo, match="no es una copia"):
        _restaurar(destino, herramientas_pg, ajeno, tmp_path)


def _zip_sin(origen: Path, destino: Path, quitar: str) -> Path:
    with zipfile.ZipFile(origen) as o, zipfile.ZipFile(destino, "w") as d:
        for item in o.infolist():
            if item.filename != quitar:
                d.writestr(item.filename, o.read(item.filename))
    return destino


@pytest.mark.parametrize("faltante", ["docvet.dump", "estudio_adjunto.csv"])
def test_valida_el_archivo_antes_de_tocar_la_base(
    faltante, copia_drive, destino_con_datos, herramientas_pg, tmp_path
):
    incompleta = _zip_sin(copia_drive, tmp_path / "incompleta.zip", faltante)
    with pytest.raises(ErrorDeRespaldo, match="no trae"):
        _restaurar(destino_con_datos, herramientas_pg, incompleta, tmp_path, reemplazar=True)
    with Session(destino_con_datos.engine) as s:
        assert s.scalar(select(Usuario.username)) == "otro"
    assert not (tmp_path / "respaldos").exists()


def test_si_falla_despues_de_vaciar_avisa_donde_esta_la_copia_previa(
    copia_drive, destino_con_datos, herramientas_pg, tmp_path
):
    corrupta = tmp_path / "corrupta.zip"
    with zipfile.ZipFile(copia_drive) as o, zipfile.ZipFile(corrupta, "w") as d:
        for item in o.infolist():
            datos = b"basura" if item.filename == "docvet.dump" else o.read(item.filename)
            d.writestr(item.filename, datos)
    with pytest.raises(ErrorDeRespaldo, match="quedó vacía o incompleta") as info:
        _restaurar(destino_con_datos, herramientas_pg, corrupta, tmp_path, reemplazar=True)
    [previa] = (tmp_path / "respaldos").glob("antes-de-restaurar-*.zip")
    assert str(previa) in str(info.value)


def test_un_reintento_en_el_mismo_minuto_no_pisa_la_copia_previa(tmp_path):
    ruta = tmp_path / "antes-de-restaurar-2026-12-18-1030-abc.zip"
    assert ruta_libre(ruta) == ruta
    ruta.write_bytes(b"1")
    segunda = ruta_libre(ruta)
    assert segunda.name == "antes-de-restaurar-2026-12-18-1030-abc-2.zip"
    segunda.write_bytes(b"2")
    assert ruta_libre(ruta).name.endswith("-abc-3.zip")


SCRIPT_PROTEGIDO = (
    b"--\n-- PostgreSQL database dump\n--\n\n\\restrict abc123\n\n"
    b"SET transaction_timeout = 0;\nSET x = 1;\n"
)


class _FalsasHerramientas:
    def __init__(self, fallos, script=SCRIPT_PROTEGIDO):
        self.fallos = fallos  # programa -> excepción
        self.llamadas = []
        self.script = script

    def ejecutar(self, programa, database_url, argumentos, **kwargs):
        self.llamadas.append((programa, list(argumentos)))
        if programa in self.fallos:
            raise self.fallos[programa]
        return b""

    def convertir_a_sql(self, dump, script):
        script.write_bytes(self.script)


def test_pg_restore_usa_transaccion_unica_y_corta_ante_errores(tmp_path):
    falsas = _FalsasHerramientas({})
    modulo_restaurar._restaurar_dump(
        "postgresql+psycopg://u:p@h/d", falsas, tmp_path / "x", tmp_path
    )
    [(programa, argumentos)] = falsas.llamadas
    assert programa == "pg_restore"
    assert {"--single-transaction", "--exit-on-error", "--no-owner", "--no-privileges"} <= set(
        argumentos
    )


def test_otro_error_de_pg_restore_se_propaga_sin_fallback(tmp_path):
    falsas = _FalsasHerramientas({"pg_restore": ErrorDeRespaldo("pg_restore falló: otra cosa")})
    with pytest.raises(ErrorDeRespaldo, match="otra cosa"):
        modulo_restaurar._restaurar_dump(
            "postgresql+psycopg://u:p@h/d", falsas, tmp_path / "x", tmp_path
        )
    assert [p for p, _ in falsas.llamadas] == ["pg_restore"]


def test_parametro_desconocido_activa_el_fallback_por_psql(tmp_path, monkeypatch):
    vaciados = []
    monkeypatch.setattr(modulo_restaurar, "_vaciar", vaciados.append)
    falsas = _FalsasHerramientas(
        {
            "pg_restore": ErrorDeRespaldo(
                'pg_restore falló: unrecognized configuration parameter "transaction_timeout"'
            )
        }
    )
    modulo_restaurar._restaurar_dump(
        "postgresql+psycopg://u:p@h/d", falsas, tmp_path / "x", tmp_path
    )
    assert [p for p, _ in falsas.llamadas] == ["pg_restore", "psql"]
    assert len(vaciados) == 1
    assert (tmp_path / "docvet.sql").read_bytes() == (
        b"--\n-- PostgreSQL database dump\n--\n\n\\restrict abc123\n\nSET x = 1;\n"
    )


@pytest.mark.parametrize(
    "script",
    [
        b"--\n-- PostgreSQL database dump\n--\n\nSET transaction_timeout = 0;\nSET x = 1;\n",
        b"SET x = 1;\n\\restrict abc123\n",
        b"",
    ],
    ids=["sin-restrict", "restrict-tarde", "vacio"],
)
def test_el_fallback_rechaza_un_script_sin_proteccion_restrict(tmp_path, monkeypatch, script):
    vaciados = []
    monkeypatch.setattr(modulo_restaurar, "_vaciar", vaciados.append)
    falsas = _FalsasHerramientas(
        {"pg_restore": ErrorDeRespaldo("pg_restore falló: unrecognized configuration parameter")},
        script=script,
    )
    with pytest.raises(ErrorDeRespaldo, match=r"17\.6"):
        modulo_restaurar._restaurar_dump(
            "postgresql+psycopg://u:p@h/d", falsas, tmp_path / "x", tmp_path
        )
    assert [p for p, _ in falsas.llamadas] == ["pg_restore"]
    assert vaciados == []


def test_si_falla_psql_del_fallback_se_incluye_el_error_original(tmp_path, monkeypatch):
    monkeypatch.setattr(modulo_restaurar, "_vaciar", lambda url: None)
    falsas = _FalsasHerramientas(
        {
            "pg_restore": ErrorDeRespaldo("pg_restore falló: unrecognized configuration parameter"),
            "psql": ErrorDeRespaldo("psql falló: boom"),
        }
    )
    with pytest.raises(ErrorDeRespaldo, match=r"boom.*pg_restore había fallado"):
        modulo_restaurar._restaurar_dump(
            "postgresql+psycopg://u:p@h/d", falsas, tmp_path / "x", tmp_path
        )
