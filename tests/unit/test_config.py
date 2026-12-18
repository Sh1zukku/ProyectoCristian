from pathlib import Path

import pytest

from docvet.config import ConfigError, Settings, load_settings

URL_ARCHIVO = "postgresql+psycopg://u:p@servidor:5432/docvet"
URL_ENTORNO = "postgresql+psycopg://u:p@localhost:5432/docvet"


def escribir_config(tmp_path: Path, contenido: str) -> Path:
    ruta = tmp_path / "config.toml"
    ruta.write_text(contenido, encoding="utf-8")
    return ruta


def test_lee_la_url_desde_el_archivo(tmp_path: Path) -> None:
    ruta = escribir_config(tmp_path, f'[database]\nurl = "{URL_ARCHIVO}"\n')

    settings = load_settings(config_path=ruta, environ={})

    assert settings.database_url == URL_ARCHIVO


def test_la_variable_de_entorno_tiene_prioridad_sobre_el_archivo(tmp_path: Path) -> None:
    ruta = escribir_config(tmp_path, f'[database]\nurl = "{URL_ARCHIVO}"\n')

    settings = load_settings(config_path=ruta, environ={"DOCVET_DATABASE_URL": URL_ENTORNO})

    assert settings.database_url == URL_ENTORNO


def test_funciona_solo_con_la_variable_de_entorno_si_no_hay_archivo(tmp_path: Path) -> None:
    settings = load_settings(
        config_path=tmp_path / "no_existe.toml",
        environ={"DOCVET_DATABASE_URL": URL_ENTORNO},
    )

    assert settings.database_url == URL_ENTORNO


def test_sin_url_lanza_error_de_configuracion(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="DOCVET_DATABASE_URL"):
        load_settings(config_path=tmp_path / "no_existe.toml", environ={})


def test_el_limite_de_adjuntos_por_defecto_es_25_mb(tmp_path: Path) -> None:
    settings = load_settings(
        config_path=tmp_path / "no_existe.toml",
        environ={"DOCVET_DATABASE_URL": URL_ENTORNO},
    )

    assert settings.max_adjunto_bytes == 25 * 1024 * 1024


def test_el_limite_de_adjuntos_se_configura_en_mb(tmp_path: Path) -> None:
    ruta = escribir_config(
        tmp_path,
        f'[database]\nurl = "{URL_ARCHIVO}"\n\n[adjuntos]\nmax_mb = 10\n',
    )

    settings = load_settings(config_path=ruta, environ={})

    assert settings.max_adjunto_bytes == 10 * 1024 * 1024


def test_un_limite_de_adjuntos_no_positivo_es_error(tmp_path: Path) -> None:
    ruta = escribir_config(
        tmp_path,
        f'[database]\nurl = "{URL_ARCHIVO}"\n\n[adjuntos]\nmax_mb = 0\n',
    )

    with pytest.raises(ConfigError, match="max_mb"):
        load_settings(config_path=ruta, environ={})


def test_la_ruta_del_archivo_se_puede_indicar_por_entorno(tmp_path: Path) -> None:
    ruta = escribir_config(tmp_path, f'[database]\nurl = "{URL_ARCHIVO}"\n')

    settings = load_settings(environ={"DOCVET_CONFIG": str(ruta)})

    assert settings.database_url == URL_ARCHIVO


def test_un_archivo_toml_invalido_es_error_de_configuracion(tmp_path: Path) -> None:
    ruta = escribir_config(tmp_path, "esto no es toml [")

    with pytest.raises(ConfigError, match=str(ruta.name)):
        load_settings(config_path=ruta, environ={})


def test_settings_es_inmutable() -> None:
    settings = Settings(database_url=URL_ENTORNO)

    with pytest.raises(AttributeError):
        settings.database_url = "otra"  # type: ignore[misc]


def test_lee_la_carpeta_de_herramientas_de_postgres(tmp_path):
    (tmp_path / "config.toml").write_text('[respaldo]\nbin = "C:/PG/17/bin"\n', encoding="utf-8")
    s = load_settings(tmp_path / "config.toml", {"DOCVET_DATABASE_URL": "postgresql+psycopg://x"})
    assert s.pg_bin == Path("C:/PG/17/bin")


def test_sin_seccion_respaldo_pg_bin_es_none(tmp_path):
    s = load_settings(tmp_path / "no.toml", {"DOCVET_DATABASE_URL": "postgresql+psycopg://x"})
    assert s.pg_bin is None


def test_respaldo_bin_que_no_es_texto_es_error(tmp_path):
    (tmp_path / "config.toml").write_text("[respaldo]\nbin = 5\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="ruta"):
        load_settings(tmp_path / "config.toml", {"DOCVET_DATABASE_URL": "postgresql+psycopg://x"})
