import os
import tempfile
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from docvet.errores import ErrorDeRespaldo, PermisoDenegado
from docvet.models.recordatorios import ConfigRecordatorios
from docvet.models.respaldo import ConfigRespaldo
from docvet.models.usuario import Usuario
from docvet.respaldo.archivo import TipoCopia, leer_manifiesto
from docvet.respaldo.herramientas import HerramientasPg
from docvet.services.respaldo import (
    ResultadoRespaldo,
    activar_respaldo,
    barrer_copias_abandonadas,
    corresponde_copiar,
    destino_del_respaldo,
    hay_que_avisar_respaldo,
    obtener_config_respaldo,
    respaldar_en_drive,
)
from tests.google_en_memoria import GoogleEnMemoria

AHORA = datetime(2026, 12, 18, 10, 0, tzinfo=UTC)
URL = "https://script.google.com/macros/s/una/exec"
REVISION = "abc123"


def _sin_pg() -> HerramientasPg:
    raise AssertionError("no tendría que buscar pg_dump")


def _falso(_database_url: str, destino: Path) -> str:
    destino.write_bytes(b"contenido de la copia")
    return REVISION


@pytest.fixture
def con_script(db_session: Session) -> ConfigRecordatorios:
    """Los recordatorios guardaron la dirección del script (aunque estén desactivados)."""
    db_session.add(
        ConfigRecordatorios(id=1, url=URL, clave_secreta="s" * 40, nombre_veterinaria="")
    )
    db_session.flush()
    return db_session.get_one(ConfigRecordatorios, 1)


def _config(session: Session) -> ConfigRespaldo:
    session.expire_all()
    return session.get_one(ConfigRespaldo, 1)


def _copiada(session: Session, propietario: Usuario, cuando: datetime) -> None:
    obtener_config_respaldo(session, propietario)
    session.execute(update(ConfigRespaldo).values(ultima_copia=cuando))


def _respaldar(fabrica, google, **opciones) -> ResultadoRespaldo:
    generar = opciones.pop("generar", _falso)
    return respaldar_en_drive(
        fabrica, google.crear, _sin_pg, "url", AHORA, generar=generar, **opciones
    )


# --- Configuración ---


def test_la_primera_vez_se_crea_activa(db_session: Session, propietario: Usuario) -> None:
    config = obtener_config_respaldo(db_session, propietario)

    assert (config.activo, config.ultima_copia, config.ultimo_error) == (True, None, None)


def test_activar_y_desactivar(db_session: Session, propietario: Usuario) -> None:
    activar_respaldo(db_session, propietario, False)
    assert _config(db_session).activo is False
    assert _config(db_session).updated_by == propietario.id

    activar_respaldo(db_session, propietario, True)
    assert _config(db_session).activo is True


def test_solo_el_propietario_configura(db_session: Session, empleado: Usuario) -> None:
    with pytest.raises(PermisoDenegado):
        obtener_config_respaldo(db_session, empleado)
    with pytest.raises(PermisoDenegado):
        activar_respaldo(db_session, empleado, False)


# --- Cuándo copiar ---


def test_destino_usa_la_url_y_la_clave_de_los_recordatorios(
    db_session: Session, con_script: ConfigRecordatorios
) -> None:
    destino = destino_del_respaldo(db_session)

    assert destino is not None
    assert (destino.url, destino.clave_secreta) == (URL, con_script.clave_secreta)


def test_corresponde_si_nunca_se_copio(
    db_session: Session, con_script: ConfigRecordatorios
) -> None:
    assert corresponde_copiar(db_session, AHORA)


def test_no_corresponde_antes_de_24_horas(
    db_session: Session, propietario: Usuario, con_script: ConfigRecordatorios
) -> None:
    _copiada(db_session, propietario, AHORA - timedelta(hours=23, minutes=59))

    assert not corresponde_copiar(db_session, AHORA)


def test_corresponde_a_las_24_horas(
    db_session: Session, propietario: Usuario, con_script: ConfigRecordatorios
) -> None:
    _copiada(db_session, propietario, AHORA - timedelta(hours=24))

    assert corresponde_copiar(db_session, AHORA)


def test_sin_url_no_corresponde(db_session: Session) -> None:
    assert destino_del_respaldo(db_session) is None
    assert not corresponde_copiar(db_session, AHORA)
    assert not hay_que_avisar_respaldo(db_session, AHORA + timedelta(days=30))


def test_con_recordatorios_desactivados_igual_copia(
    db_session: Session, con_script: ConfigRecordatorios
) -> None:
    con_script.activo = False
    db_session.flush()

    assert destino_del_respaldo(db_session) is not None
    assert corresponde_copiar(db_session, AHORA)


def test_desactivada_no_copia(
    db_session: Session, propietario: Usuario, con_script: ConfigRecordatorios
) -> None:
    activar_respaldo(db_session, propietario, False)

    assert destino_del_respaldo(db_session) is None
    assert not corresponde_copiar(db_session, AHORA)
    assert not hay_que_avisar_respaldo(db_session, AHORA + timedelta(days=30))


def test_avisa_a_los_3_dias_contando_desde_la_creacion(
    db_session: Session, propietario: Usuario, con_script: ConfigRecordatorios
) -> None:
    obtener_config_respaldo(db_session, propietario)
    creada = AHORA - timedelta(days=3)
    db_session.execute(update(ConfigRespaldo).values(created_at=creada))

    assert not hay_que_avisar_respaldo(db_session, AHORA)
    assert hay_que_avisar_respaldo(db_session, AHORA + timedelta(minutes=1))


def test_avisa_a_los_3_dias_de_la_ultima_copia(
    db_session: Session, propietario: Usuario, con_script: ConfigRecordatorios
) -> None:
    _copiada(db_session, propietario, AHORA - timedelta(days=2))
    db_session.execute(update(ConfigRespaldo).values(created_at=AHORA - timedelta(days=30)))

    assert not hay_que_avisar_respaldo(db_session, AHORA)
    assert hay_que_avisar_respaldo(db_session, AHORA + timedelta(days=1, minutes=1))


# --- Respaldar ---


def test_respaldar_sube_y_anota(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    db_session: Session,
    con_script: ConfigRecordatorios,
) -> None:
    google.version = 3

    assert _respaldar(fabrica, google) is ResultadoRespaldo.HECHA

    [(nombre, contenido)] = google.respaldos
    assert nombre == f"docvet-2026-12-18-1000-{REVISION}.zip"
    assert contenido == b"contenido de la copia"
    config = _config(db_session)
    assert (config.ultima_copia, config.ultimo_intento) == (AHORA, AHORA)
    assert (config.ultimo_error, config.ultimo_archivo) == (None, nombre)
    assert db_session.get_one(ConfigRecordatorios, 1, populate_existing=True).version_script == 3


def test_respaldar_borra_un_error_anterior(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    db_session: Session,
    con_script: ConfigRecordatorios,
) -> None:
    google.acepta_respaldo = False
    _respaldar(fabrica, google)
    google.acepta_respaldo = True

    _respaldar(fabrica, google, forzar=True)

    assert _config(db_session).ultimo_error is None


def test_script_desactualizado_queda_como_error(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    db_session: Session,
    con_script: ConfigRecordatorios,
) -> None:
    google.acepta_respaldo = False

    assert _respaldar(fabrica, google) is ResultadoRespaldo.FALLIDA

    config = _config(db_session)
    assert "desactualizado" in (config.ultimo_error or "")
    assert config.ultimo_intento == AHORA
    assert config.ultima_copia is None
    assert google.respaldos == []


def test_no_corresponde_no_sube_nada(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    db_session: Session,
    propietario: Usuario,
    con_script: ConfigRecordatorios,
) -> None:
    _copiada(db_session, propietario, AHORA - timedelta(hours=1))

    assert _respaldar(fabrica, google) is ResultadoRespaldo.NO_CORRESPONDE
    assert google.respaldos == []


def test_sin_destino_no_corresponde(
    fabrica: Callable[[], Session], google: GoogleEnMemoria
) -> None:
    assert _respaldar(fabrica, google, forzar=True) is ResultadoRespaldo.NO_CORRESPONDE


def test_forzar_copia_aunque_se_haya_copiado_hace_poco(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    db_session: Session,
    propietario: Usuario,
    con_script: ConfigRecordatorios,
) -> None:
    _copiada(db_session, propietario, AHORA - timedelta(hours=1))

    assert _respaldar(fabrica, google, forzar=True) is ResultadoRespaldo.HECHA
    assert len(google.respaldos) == 1
    assert _config(db_session).ultima_copia == AHORA


def test_respaldar_borra_el_zip_temporal_aunque_falle(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    db_session: Session,
    con_script: ConfigRecordatorios,
) -> None:
    rutas: list[Path] = []

    def generar_y_subir_a_un_script_que_rechaza(url: str, destino: Path) -> str:
        _falso(url, destino)
        rutas.append(destino)
        return REVISION

    google.acepta_respaldo = False
    _respaldar(fabrica, google, generar=generar_y_subir_a_un_script_que_rechaza)
    assert rutas and not rutas[0].exists() and not rutas[0].parent.exists()

    def generar_que_falla(url: str, destino: Path) -> str:
        _falso(url, destino)
        rutas.append(destino)
        raise ErrorDeRespaldo("No se pudo generar la copia.")

    assert _respaldar(fabrica, google, generar=generar_que_falla) is ResultadoRespaldo.FALLIDA
    assert not rutas[1].parent.exists()
    assert _config(db_session).ultimo_error == "No se pudo generar la copia."


def test_error_inesperado_se_anota_con_mensaje_generico_y_se_relanza(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    db_session: Session,
    con_script: ConfigRecordatorios,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def generar_que_rompe(_url: str, _destino: Path) -> str:
        raise RuntimeError("secreto interno")

    with pytest.raises(RuntimeError):
        _respaldar(fabrica, google, generar=generar_que_rompe)

    config = _config(db_session)
    assert config.ultimo_error is not None
    assert "secreto interno" not in config.ultimo_error
    assert config.ultimo_intento == AHORA


def test_el_error_se_registra_en_el_log(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    con_script: ConfigRecordatorios,
    caplog: pytest.LogCaptureFixture,
) -> None:
    google.acepta_respaldo = False
    with caplog.at_level("WARNING", logger="docvet"):
        _respaldar(fabrica, google)

    assert any("desactualizado" in r.getMessage() for r in caplog.records)
    assert not any(con_script.clave_secreta in r.getMessage() for r in caplog.records)


def test_copia_real_de_punta_a_punta(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    con_script: ConfigRecordatorios,
    db_session: Session,
    herramientas_pg: HerramientasPg,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    resultado = respaldar_en_drive(
        fabrica, google.crear, lambda: herramientas_pg, test_database_url, AHORA
    )

    assert resultado is ResultadoRespaldo.HECHA
    nombre, contenido = google.respaldos[0]
    archivo = tmp_path / nombre
    archivo.write_bytes(contenido)
    manifiesto = leer_manifiesto(archivo)
    assert manifiesto.tipo is TipoCopia.SIN_ADJUNTOS
    assert nombre == f"docvet-2026-12-18-1000-{manifiesto.revision}.zip"


# --- Copias abandonadas en %TEMP% ---


def _carpeta_con_antiguedad(raiz: Path, nombre: str, horas: float) -> Path:
    carpeta = raiz / nombre
    carpeta.mkdir()
    (carpeta / "copia.zip").write_bytes(b"x")
    viejo = time.time() - horas * 3600
    os.utime(carpeta, (viejo, viejo))
    return carpeta


def test_barre_las_carpetas_de_copia_abandonadas(tmp_path: Path) -> None:
    vieja = _carpeta_con_antiguedad(tmp_path, "docvet-respaldo-vieja", 2)
    reciente = _carpeta_con_antiguedad(tmp_path, "docvet-respaldo-reciente", 0.1)
    ajena = _carpeta_con_antiguedad(tmp_path, "otra-cosa", 5)
    barrer_copias_abandonadas(tmp_path)
    assert not vieja.exists()
    assert reciente.exists() and ajena.exists()


def test_respaldar_barra_las_abandonadas_y_usa_el_prefijo(
    fabrica: Callable[[], Session],
    google: GoogleEnMemoria,
    con_script: ConfigRecordatorios,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    vieja = _carpeta_con_antiguedad(tmp_path, "docvet-respaldo-vieja", 3)
    carpetas: list[Path] = []

    def generar(url: str, destino: Path) -> str:
        carpetas.append(destino.parent)
        return _falso(url, destino)

    assert _respaldar(fabrica, google, forzar=True, generar=generar) is ResultadoRespaldo.HECHA
    assert not vieja.exists()
    assert carpetas[0].name.startswith("docvet-respaldo-") and carpetas[0].parent == tmp_path
