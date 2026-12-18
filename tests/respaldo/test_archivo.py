import json
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from docvet.db.migraciones import revision_del_programa
from docvet.errores import ErrorDeRespaldo
from docvet.models.estudios import TipoEstudio
from docvet.models.usuario import Usuario
from docvet.respaldo.archivo import (
    Manifiesto,
    TipoCopia,
    conservar_ultimas,
    generar_copia,
    leer_manifiesto,
    nombre_copia,
)
from docvet.respaldo.herramientas import HerramientasPg
from docvet.services.adjuntos import agregar_adjunto
from docvet.services.esquemas import DatosEstudio
from docvet.services.estudios import registrar_estudio
from tests.respaldo.conftest import CONTENIDO_DE_PRUEBA, MAX_BYTES


def _pg_restore(herramientas: HerramientasPg, dump: Path, *argumentos: str) -> str:
    """Lee un dump sin tocar ninguna base (pg_restore sin -d)."""
    exe = next(herramientas.bin.glob("pg_restore*"))
    salida = subprocess.run([str(exe), *argumentos, str(dump)], capture_output=True, check=True)
    return salida.stdout.decode("utf-8", errors="replace")


def _extraer_dump(zip_: Path, destino: Path) -> Path:
    with zipfile.ZipFile(zip_) as z:
        return Path(z.extract("docvet.dump", destino))


def test_copia_sin_adjuntos_no_trae_el_contenido(base_con_datos, herramientas_pg, tmp_path):
    m = generar_copia(
        base_con_datos.url, herramientas_pg, tmp_path / "c.zip", TipoCopia.SIN_ADJUNTOS
    )
    with zipfile.ZipFile(tmp_path / "c.zip") as z:
        assert set(z.namelist()) == {"docvet.dump", "estudio_adjunto.csv", "manifiesto.json"}
        csv_texto = z.read("estudio_adjunto.csv").decode()
        assert "contenido" not in csv_texto.splitlines()[0].split(",")
        assert "informe.pdf" in csv_texto and "viejo.pdf" in csv_texto
        assert "contenido-secreto" not in csv_texto
        assert CONTENIDO_DE_PRUEBA not in z.read("docvet.dump")
    dump = _extraer_dump(tmp_path / "c.zip", tmp_path)
    # El dump va comprimido: se prueba contra su contenido descomprimido.
    assert "TABLE DATA public estudio_adjunto" not in _pg_restore(herramientas_pg, dump, "-l")
    datos = _pg_restore(herramientas_pg, dump, "--data-only", "-f", "-")
    assert CONTENIDO_DE_PRUEBA.hex() not in datos
    assert "Hemograma" in datos
    assert m.adjuntos == 2 and m.revision == revision_del_programa()
    assert m.tipo is TipoCopia.SIN_ADJUNTOS and m.formato == 1


def test_copia_completa_trae_el_contenido(base_con_datos, herramientas_pg, tmp_path):
    generar_copia(base_con_datos.url, herramientas_pg, tmp_path / "c.zip", TipoCopia.COMPLETA)
    with zipfile.ZipFile(tmp_path / "c.zip") as z:
        assert "estudio_adjunto.csv" not in z.namelist()
    dump = _extraer_dump(tmp_path / "c.zip", tmp_path)
    assert "TABLE DATA public estudio_adjunto" in _pg_restore(herramientas_pg, dump, "-l")
    datos = _pg_restore(herramientas_pg, dump, "--data-only", "-f", "-")
    assert CONTENIDO_DE_PRUEBA.hex() in datos


def test_copia_y_csv_usan_el_mismo_snapshot(base_con_datos, herramientas_pg, tmp_path, monkeypatch):
    # Mientras corre pg_dump, otra conexión agrega un estudio con su adjunto y confirma:
    # ni el dump ni el CSV lo traen.
    original = HerramientasPg.ejecutar
    agregado = []

    def ejecutar_con_escritura(self, programa, database_url, argumentos, **kwargs):
        if programa == "pg_dump" and not agregado:
            with Session(base_con_datos.engine) as session:
                actor = session.get(Usuario, base_con_datos.propietario_id)
                estudio = registrar_estudio(
                    session,
                    actor,
                    base_con_datos.paciente_id,
                    DatosEstudio(
                        tipo=TipoEstudio.LABORATORIO,
                        fecha=datetime.now(UTC).date(),
                        descripcion="Estudio tardio",
                    ),
                )
                agregar_adjunto(
                    session,
                    actor,
                    estudio.id,
                    "tardio.pdf",
                    b"%PDF-1.4 tardio",
                    max_bytes=MAX_BYTES,
                )
                session.commit()
            agregado.append(True)
        return original(self, programa, database_url, argumentos, **kwargs)

    monkeypatch.setattr(HerramientasPg, "ejecutar", ejecutar_con_escritura)

    m = generar_copia(
        base_con_datos.url, herramientas_pg, tmp_path / "c.zip", TipoCopia.SIN_ADJUNTOS
    )

    assert agregado, "la escritura concurrente no se hizo"
    with base_con_datos.engine.connect() as conexion:
        assert conexion.scalar(text("SELECT count(*) FROM estudio_adjunto")) == 3
    with zipfile.ZipFile(tmp_path / "c.zip") as z:
        assert "tardio" not in z.read("estudio_adjunto.csv").decode()
    dump = _extraer_dump(tmp_path / "c.zip", tmp_path)
    datos = _pg_restore(herramientas_pg, dump, "--data-only", "-f", "-")
    assert "Hemograma" in datos
    assert "Estudio tardio" not in datos
    assert m.adjuntos == 2


def test_la_copia_deja_el_manifiesto_legible(base_con_datos, herramientas_pg, tmp_path):
    m = generar_copia(base_con_datos.url, herramientas_pg, tmp_path / "c.zip", TipoCopia.COMPLETA)
    leido = leer_manifiesto(tmp_path / "c.zip")
    assert leido == m
    assert leido.creada.tzinfo is not None
    assert not (tmp_path / "c.parcial").exists()


def test_si_falla_no_queda_el_parcial(base_con_datos, herramientas_pg, tmp_path):
    url_mala = base_con_datos.url.replace("docvet_copia_test", "no_existe_test")
    with pytest.raises(ErrorDeRespaldo):
        generar_copia(url_mala, herramientas_pg, tmp_path / "c.zip", TipoCopia.COMPLETA)
    assert list(tmp_path.iterdir()) == []


def test_leer_manifiesto_rechaza_un_zip_ajeno(tmp_path):
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr("hola.txt", "x")
    with pytest.raises(ErrorDeRespaldo, match="no es una copia"):
        leer_manifiesto(tmp_path / "x.zip")


def test_leer_manifiesto_rechaza_un_archivo_que_no_es_zip(tmp_path):
    (tmp_path / "x.zip").write_text("no soy un zip")
    with pytest.raises(ErrorDeRespaldo, match="no es una copia"):
        leer_manifiesto(tmp_path / "x.zip")


def test_leer_manifiesto_rechaza_una_version_mas_nueva(tmp_path):
    manifiesto = {
        "formato": 2,
        "tipo": "completa",
        "revision": "abc",
        "version_docvet": "9",
        "creada": datetime.now(UTC).isoformat(),
        "adjuntos": 0,
    }
    with zipfile.ZipFile(tmp_path / "x.zip", "w") as z:
        z.writestr("manifiesto.json", json.dumps(manifiesto))
    with pytest.raises(ErrorDeRespaldo, match="versión más nueva"):
        leer_manifiesto(tmp_path / "x.zip")


def test_nombre_copia():
    ahora = datetime(2026, 12, 18, 9, 30)
    assert (
        nombre_copia("docvet", ahora, "cc6d044b76c3") == "docvet-2026-12-18-0930-cc6d044b76c3.zip"
    )


def test_conservar_ultimas(tmp_path):
    for dia in range(1, 8):
        (tmp_path / f"antes-de-actualizar-2026-12-0{dia}-0900-abc.zip").touch()
    (tmp_path / "otra-cosa.zip").touch()
    borrados = conservar_ultimas(tmp_path, "antes-de-actualizar-", 5)
    assert [p.name[20:30] for p in borrados] == ["2026-12-01", "2026-12-02"]
    assert (tmp_path / "otra-cosa.zip").exists()
    assert len(list(tmp_path.glob("antes-de-actualizar-*.zip"))) == 5


def test_manifiesto_es_inmutable():
    m = Manifiesto(1, TipoCopia.COMPLETA, "r", "v", datetime.now(UTC), 0)
    with pytest.raises(AttributeError):
        m.adjuntos = 1  # type: ignore[misc]


def test_el_dump_temporal_queda_junto_al_destino(base_con_datos, herramientas_pg, tmp_path):
    """Así una copia abandonada queda bajo la carpeta que se barre, no suelta en %TEMP%."""
    carpetas: list[Path] = []

    class Espia:
        def ejecutar(self, programa, url, argumentos):
            dump = Path(argumentos[argumentos.index("-f") + 1])
            carpetas.append(dump.parent.parent)
            return herramientas_pg.ejecutar(programa, url, argumentos)

    generar_copia(base_con_datos.url, Espia(), tmp_path / "c.zip", TipoCopia.COMPLETA)
    assert carpetas == [tmp_path]
