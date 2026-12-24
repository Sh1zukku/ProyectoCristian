import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from docvet import admin
from docvet.admin import Chequeo, main, verificar_instalacion
from docvet.config import Settings
from docvet.respaldo.archivo import TipoCopia, generar_copia

# El chequeo de la traducción crea una QCoreApplication si no hay ninguna. En el proceso
# de pytest quedaría como la única app, y el primer widget de tests/ui abortaría todo.
pytestmark = pytest.mark.usefixtures("qapp")


@pytest.fixture
def settings_de_test(test_database_url, herramientas_pg) -> Settings:
    return Settings(database_url=test_database_url, pg_bin=herramientas_pg.bin)


@pytest.fixture
def entorno_de_admin(monkeypatch, tmp_path):
    """``main`` no toca el .env ni la carpeta de copias reales."""
    monkeypatch.setattr(admin, "cargar_entorno", lambda carpeta: None)
    monkeypatch.setattr(admin, "carpeta_configuracion", lambda: tmp_path)
    monkeypatch.setattr(admin, "carpeta_respaldos_locales", lambda: tmp_path / "respaldos")


def test_verificar_todo_bien(settings_de_test, tmp_path):
    chequeos = verificar_instalacion(settings_de_test, tmp_path / "respaldos")
    assert [c.nombre for c in chequeos if not c.ok] == []
    assert [c.nombre for c in chequeos] == [
        "Configuración",
        "Base de datos",
        "Migraciones",
        "Script de Gmail",
        "Traducción de Qt",
        "Archivos temporales",
        "Carpeta de copias",
        "Herramientas de PostgreSQL",
    ]
    assert (tmp_path / "respaldos").is_dir()
    assert list((tmp_path / "respaldos").iterdir()) == []


def test_verificar_sigue_aunque_falle_la_base(tmp_path):
    settings = Settings(database_url="postgresql+psycopg://x:y@localhost:1/nada")
    chequeos = verificar_instalacion(settings, tmp_path)
    assert not next(c for c in chequeos if c.nombre == "Base de datos").ok
    assert next(c for c in chequeos if c.nombre == "Script de Gmail").ok
    assert len(chequeos) == 8


def test_verificar_no_deja_a_los_tests_de_ui_sin_qapplication(tmp_path):
    settings = Settings(database_url="postgresql+psycopg://x:y@localhost:1/nada")
    verificar_instalacion(settings, tmp_path)
    assert isinstance(QCoreApplication.instance(), QApplication)


def test_main_verificar_sale_con_1_si_algo_falla(capsys, monkeypatch, entorno_de_admin):
    monkeypatch.setattr(admin, "load_settings", lambda ruta=None: Settings(database_url="x"))
    monkeypatch.setattr(
        admin,
        "verificar_instalacion",
        lambda settings, carpeta: [Chequeo("Uno", True, "bien"), Chequeo("Dos", False, "mal")],
    )
    assert main(["verificar"]) == 1
    salida = capsys.readouterr().out
    assert "✔ Uno: bien" in salida
    assert "✘ Dos: mal" in salida


def test_main_verificar_sale_con_0_si_todo_esta_bien(capsys, monkeypatch, entorno_de_admin):
    monkeypatch.setattr(admin, "load_settings", lambda ruta=None: Settings(database_url="x"))
    monkeypatch.setattr(
        admin, "verificar_instalacion", lambda settings, carpeta: [Chequeo("Uno", True, "bien")]
    )
    assert main(["verificar"]) == 0


def test_main_sin_configuracion_imprime_el_motivo_y_sale_con_1(
    capsys, monkeypatch, entorno_de_admin
):
    monkeypatch.delenv("DOCVET_DATABASE_URL", raising=False)
    assert main(["verificar"]) == 1
    assert "Falta la URL de la base de datos" in capsys.readouterr().out


def test_main_restaurar_sin_reemplazar_en_base_con_datos_sale_con_1(
    capsys, monkeypatch, entorno_de_admin, base_con_datos, herramientas_pg, tmp_path
):
    copia = tmp_path / "copia.zip"
    generar_copia(base_con_datos.url, herramientas_pg, copia, TipoCopia.COMPLETA)
    monkeypatch.setenv("DOCVET_DATABASE_URL", base_con_datos.url)
    monkeypatch.setenv("DOCVET_CONFIG", str(tmp_path / "no-existe.toml"))
    monkeypatch.setattr(admin, "buscar_herramientas", lambda configurado: herramientas_pg)
    assert main(["restaurar", str(copia)]) == 1
    assert "--reemplazar" in capsys.readouterr().out


def test_main_restaurar_en_base_vacia_imprime_el_manifiesto(
    capsys, monkeypatch, entorno_de_admin, base_con_datos, herramientas_pg, tmp_path, url_aparte
):
    copia = tmp_path / "copia.zip"
    generar_copia(base_con_datos.url, herramientas_pg, copia, TipoCopia.COMPLETA)
    monkeypatch.setenv("DOCVET_DATABASE_URL", url_aparte)
    monkeypatch.setenv("DOCVET_CONFIG", str(tmp_path / "no-existe.toml"))
    monkeypatch.setattr(admin, "buscar_herramientas", lambda configurado: herramientas_pg)
    from sqlalchemy import text

    from docvet.db.sesion import crear_engine

    engine = crear_engine(url_aparte)
    with engine.begin() as con:
        con.execute(text("DROP SCHEMA public CASCADE"))
        con.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    assert main(["restaurar", str(copia)]) == 0
    salida = capsys.readouterr().out
    assert "completa" in salida.lower()
    assert "Listo. Abrí DocVet y probá la conexión de los recordatorios." in salida


def test_main_restaurar_archivo_inexistente_sale_con_1_sin_traceback(
    capsys, monkeypatch, entorno_de_admin, test_database_url, herramientas_pg, tmp_path
):
    monkeypatch.setenv("DOCVET_DATABASE_URL", test_database_url)
    monkeypatch.setenv("DOCVET_CONFIG", str(tmp_path / "no-existe.toml"))
    monkeypatch.setattr(admin, "buscar_herramientas", lambda configurado: herramientas_pg)
    assert main(["restaurar", str(tmp_path / "nada.zip")]) == 1
    assert capsys.readouterr().out.strip() != ""


def test_main_restaurar_con_base_inalcanzable_sale_con_1_sin_traceback(
    capsys, monkeypatch, entorno_de_admin, herramientas_pg, tmp_path, base_con_datos
):
    copia = tmp_path / "copia.zip"
    generar_copia(base_con_datos.url, herramientas_pg, copia, TipoCopia.COMPLETA)
    monkeypatch.setenv("DOCVET_DATABASE_URL", "postgresql+psycopg://x:y@localhost:1/nada")
    monkeypatch.setenv("DOCVET_CONFIG", str(tmp_path / "no-existe.toml"))
    monkeypatch.setattr(admin, "buscar_herramientas", lambda configurado: herramientas_pg)
    assert main(["restaurar", str(copia)]) == 1
    assert "base de datos" in capsys.readouterr().out.lower()


def test_main_sin_conexion_nombra_la_ubicacion_del_archivo(
    capsys, monkeypatch, entorno_de_admin, herramientas_pg, tmp_path, base_con_datos
):
    copia = tmp_path / "copia.zip"
    generar_copia(base_con_datos.url, herramientas_pg, copia, TipoCopia.COMPLETA)
    monkeypatch.setenv("DOCVET_DATABASE_URL", "postgresql+psycopg://x:y@localhost:1/nada")
    monkeypatch.setenv("DOCVET_CONFIG", str(tmp_path / "no-existe.toml"))
    monkeypatch.setattr(admin, "buscar_herramientas", lambda configurado: herramientas_pg)
    assert main(["restaurar", str(copia)]) == 1
    assert str(tmp_path / ".env") in capsys.readouterr().out


def test_main_verificar_con_error_no_dice_restaurar(capsys, monkeypatch, entorno_de_admin):
    def falla(_carpeta):
        raise OSError("disco roto")

    monkeypatch.setattr(admin, "_verificar", falla)
    assert main(["verificar"]) == 1
    salida = capsys.readouterr().out
    assert "disco roto" in salida and "restaurar" not in salida


def test_main_restaurar_con_error_dice_que_no_se_pudo_restaurar(
    capsys, monkeypatch, entorno_de_admin, tmp_path
):
    monkeypatch.setattr(admin, "_restaurar", lambda *_: (_ for _ in ()).throw(OSError("x")))
    assert main(["restaurar", str(tmp_path / "x.zip")]) == 1
    assert "No se pudo restaurar: x" in capsys.readouterr().out
