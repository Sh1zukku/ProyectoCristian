from collections.abc import Callable
from datetime import date, timedelta

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from docvet.auth.permisos import Permiso
from docvet.errores import DatosInvalidos, NoEncontrado, OperacionNoPermitida, PermisoDenegado
from docvet.models.cliente import Cliente
from docvet.models.estudios import TipoEstudio
from docvet.models.paciente import Paciente, Sexo
from docvet.models.sanidad import TipoDesparasitacion
from docvet.models.usuario import Usuario
from docvet.services.clientes import dar_de_baja_cliente
from docvet.services.clinica import anular_consulta, registrar_consulta
from docvet.services.edad import Edad, calcular_edad
from docvet.services.esquemas import (
    DatosAntirrabica,
    DatosConsulta,
    DatosDesparasitacion,
    DatosEstudio,
    DatosPaciente,
    DatosVacuna,
)
from docvet.services.estudios import anular_estudio, registrar_estudio
from docvet.services.pacientes import (
    crear_paciente,
    dar_de_baja_paciente,
    editar_paciente,
    listar_pacientes,
    marcar_fallecido,
    obtener_paciente,
    reactivar_paciente,
)
from docvet.services.sanidad import (
    anular_vacuna,
    registrar_antirrabica,
    registrar_desparasitacion,
    registrar_vacuna,
)
from tests.services.conftest import FIRULAIS

ConPermisos = Callable[..., Usuario]

# --- Alta ---


def test_crear_paciente_con_permiso_registra_auditoria(
    db_session: Session, cliente: Cliente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.PACIENTES_EDITAR)

    paciente = crear_paciente(db_session, empleado, cliente.id, FIRULAIS)

    assert paciente.id is not None
    assert paciente.cliente is cliente
    assert (paciente.especie, paciente.raza, paciente.sexo) == ("Canino", "Caniche", Sexo.MACHO)
    assert paciente.activo is True
    assert paciente.fallecido is False
    assert paciente.created_by == paciente.updated_by == empleado.id


def test_crear_paciente_sin_permiso_lanza_permiso_denegado(
    db_session: Session, cliente: Cliente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.CLIENTES_EDITAR)

    with pytest.raises(PermisoDenegado):
        crear_paciente(db_session, empleado, cliente.id, FIRULAIS)


def test_especie_y_raza_son_texto_libre(
    db_session: Session, propietario: Usuario, cliente: Cliente
) -> None:
    datos = DatosPaciente(nombre="Pepe", especie="  Hurón ", raza="")

    paciente = crear_paciente(db_session, propietario, cliente.id, datos)

    assert paciente.especie == "Hurón"
    assert paciente.raza is None
    assert paciente.sexo is Sexo.DESCONOCIDO


def test_especie_vacia_lanza_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosPaciente(nombre="Pepe", especie="   ")


def test_no_se_agregan_animales_a_un_cliente_dado_de_baja(
    db_session: Session, propietario: Usuario, cliente: Cliente
) -> None:
    dar_de_baja_cliente(db_session, propietario, cliente.id)

    with pytest.raises(OperacionNoPermitida):
        crear_paciente(db_session, propietario, cliente.id, FIRULAIS)


def test_crear_paciente_para_cliente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        crear_paciente(db_session, propietario, 999_999, FIRULAIS)


# --- Validaciones de edad ---


def test_fecha_de_nacimiento_y_edad_declarada_juntas_lanzan_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosPaciente(
            nombre="Tom",
            especie="Felino",
            fecha_nacimiento=date(2020, 1, 1),
            edad_declarada_anios=2,
            edad_declarada_fecha=date(2025, 1, 1),
        )


def test_edad_declarada_sin_fecha_lanza_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosPaciente(nombre="Tom", especie="Felino", edad_declarada_anios=2)


def test_meses_declarados_sin_anios_lanza_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosPaciente(
            nombre="Tom",
            especie="Felino",
            edad_declarada_meses=6,
            edad_declarada_fecha=date(2025, 1, 1),
        )


def test_meses_declarados_fuera_de_rango_lanza_validation_error() -> None:
    with pytest.raises(ValidationError):
        DatosPaciente(
            nombre="Tom",
            especie="Felino",
            edad_declarada_anios=1,
            edad_declarada_meses=12,
            edad_declarada_fecha=date(2025, 1, 1),
        )


@pytest.mark.parametrize("campo", ["fecha_nacimiento", "edad_declarada_fecha"])
def test_fechas_futuras_lanzan_validation_error(campo: str) -> None:
    manana = date.today() + timedelta(days=1)
    datos = {"edad_declarada_anios": 1} if campo == "edad_declarada_fecha" else {}

    with pytest.raises(ValidationError):
        DatosPaciente(nombre="Tom", especie="Felino", **{campo: manana}, **datos)


# --- Edición, baja, reactivación y fallecimiento ---


def test_editar_paciente_reemplaza_datos(
    db_session: Session, cliente: Cliente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.PACIENTES_EDITAR)
    paciente = crear_paciente(
        db_session,
        empleado,
        cliente.id,
        DatosPaciente(
            nombre="Tom",
            especie="Felino",
            edad_declarada_anios=2,
            edad_declarada_fecha=date(2025, 1, 1),
        ),
    )

    editado = editar_paciente(
        db_session,
        empleado,
        paciente.id,
        DatosPaciente(nombre="Tomás", especie="Felino", fecha_nacimiento=date(2022, 6, 1)),
    )

    assert editado.nombre == "Tomás"
    assert editado.fecha_nacimiento == date(2022, 6, 1)
    assert editado.edad_declarada_anios is None
    assert editado.edad_declarada_fecha is None
    assert editado.updated_by == empleado.id


def test_editar_paciente_sin_permiso_lanza_permiso_denegado(
    db_session: Session, empleado: Usuario, paciente: Paciente
) -> None:
    with pytest.raises(PermisoDenegado):
        editar_paciente(db_session, empleado, paciente.id, FIRULAIS)


def test_dar_de_baja_con_motivo_y_reactivar_paciente(
    db_session: Session, paciente: Paciente, con_permisos: ConPermisos
) -> None:
    empleado = con_permisos(Permiso.PACIENTES_EDITAR)

    dado_de_baja = dar_de_baja_paciente(db_session, empleado, paciente.id, " Lo regalaron ")
    assert dado_de_baja.activo is False
    assert dado_de_baja.motivo_baja == "Lo regalaron"
    assert dado_de_baja.updated_by == empleado.id

    reactivado = reactivar_paciente(db_session, empleado, paciente.id)
    assert reactivado.activo is True
    assert reactivado.motivo_baja is None


def test_dar_de_baja_paciente_sin_permiso_lanza_permiso_denegado(
    db_session: Session, empleado: Usuario, paciente: Paciente
) -> None:
    with pytest.raises(PermisoDenegado):
        dar_de_baja_paciente(db_session, empleado, paciente.id)


def test_marcar_fallecido_con_fecha_y_desmarcar(
    db_session: Session, propietario: Usuario, cliente: Cliente, paciente: Paciente
) -> None:
    fallecido = marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 11, 30))

    assert fallecido.fallecido is True
    assert fallecido.fecha_fallecimiento == date(2026, 11, 30)
    assert fallecido.activo is True
    assert paciente in listar_pacientes(db_session, propietario, cliente.id)

    corregido = marcar_fallecido(db_session, propietario, paciente.id, fallecido=False)

    assert corregido.fallecido is False
    assert corregido.fecha_fallecimiento is None


def test_marcar_fallecido_sin_fecha_usa_la_de_hoy(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    fallecido = marcar_fallecido(db_session, propietario, paciente.id)

    assert fallecido.fecha_fallecimiento == date.today()


def test_fecha_de_fallecimiento_futura_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    with pytest.raises(DatosInvalidos):
        marcar_fallecido(
            db_session, propietario, paciente.id, fecha=date.today() + timedelta(days=1)
        )


def test_fecha_de_fallecimiento_anterior_al_nacimiento_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    with pytest.raises(DatosInvalidos):
        marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2019, 1, 1))


def test_marcar_fallecido_sin_permiso_lanza_permiso_denegado(
    db_session: Session, empleado: Usuario, paciente: Paciente
) -> None:
    with pytest.raises(PermisoDenegado):
        marcar_fallecido(db_session, empleado, paciente.id)


def test_la_edad_de_un_fallecido_no_sigue_avanzando(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2024, 3, 15))

    assert calcular_edad(paciente, date(2030, 1, 1)) == Edad(4, 0)


@pytest.mark.parametrize("operacion", ["editar", "baja", "reactivar", "fallecido", "obtener"])
def test_operar_sobre_un_paciente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario, operacion: str
) -> None:
    acciones = {
        "editar": lambda: editar_paciente(db_session, propietario, 999_999, FIRULAIS),
        "baja": lambda: dar_de_baja_paciente(db_session, propietario, 999_999),
        "reactivar": lambda: reactivar_paciente(db_session, propietario, 999_999),
        "fallecido": lambda: marcar_fallecido(db_session, propietario, 999_999),
        "obtener": lambda: obtener_paciente(db_session, propietario, 999_999),
    }

    with pytest.raises(NoEncontrado):
        acciones[operacion]()


# --- Lectura ---


def test_listar_pacientes_ordenados_y_puede_excluir_inactivos(
    db_session: Session, propietario: Usuario, cliente: Cliente
) -> None:
    tom = crear_paciente(
        db_session, propietario, cliente.id, DatosPaciente(nombre="Tom", especie="Felino")
    )
    ana = crear_paciente(
        db_session, propietario, cliente.id, DatosPaciente(nombre="Ana", especie="Canino")
    )
    dar_de_baja_paciente(db_session, propietario, tom.id)

    assert listar_pacientes(db_session, propietario, cliente.id) == [ana, tom]
    assert listar_pacientes(db_session, propietario, cliente.id, incluir_inactivos=False) == [ana]


def test_listar_pacientes_de_cliente_inexistente_lanza_no_encontrado(
    db_session: Session, propietario: Usuario
) -> None:
    with pytest.raises(NoEncontrado):
        listar_pacientes(db_session, propietario, 999_999)


def test_cualquier_usuario_activo_puede_leer_pacientes(
    db_session: Session, empleado: Usuario, cliente: Cliente, paciente: Paciente
) -> None:
    assert obtener_paciente(db_session, empleado, paciente.id) is paciente
    assert listar_pacientes(db_session, empleado, cliente.id) == [paciente]


def test_la_edad_de_un_paciente_guardado_se_calcula(paciente: Paciente) -> None:
    assert calcular_edad(paciente, date(2026, 12, 9)) == Edad(6, 8)


def test_editar_nacimiento_posterior_al_fallecimiento_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2024, 3, 15))

    with pytest.raises(DatosInvalidos):
        editar_paciente(
            db_session,
            propietario,
            paciente.id,
            DatosPaciente(nombre="Firulais", especie="Canino", fecha_nacimiento=date(2025, 1, 1)),
        )


def test_una_edicion_rechazada_no_deja_cambios_pendientes(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2024, 3, 15))

    with pytest.raises(DatosInvalidos):
        editar_paciente(
            db_session,
            propietario,
            paciente.id,
            DatosPaciente(nombre="Otro", especie="Canino", fecha_nacimiento=date(2025, 1, 1)),
        )
    db_session.flush()
    db_session.expire_all()

    guardado = db_session.get(Paciente, paciente.id)
    assert guardado is not None
    assert guardado.nombre == "Firulais"
    assert guardado.fecha_nacimiento == date(2020, 3, 15)


# --- Coherencia con los registros médicos ---


def _vacunar(session: Session, actor: Usuario, paciente: Paciente, fecha: date):
    datos = DatosVacuna(nombre_comercial="Nobivac", fecha_aplicacion=fecha)
    return registrar_vacuna(session, actor, paciente.id, datos)


def test_marcar_fallecido_antes_de_un_registro_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _vacunar(db_session, propietario, paciente, date(2026, 12, 5))

    with pytest.raises(OperacionNoPermitida, match="posteriores a la fecha de fallecimiento"):
        marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))

    assert paciente.fallecido is False
    assert paciente.fecha_fallecimiento is None


def test_marcar_fallecido_el_mismo_dia_del_ultimo_registro_se_permite(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _vacunar(db_session, propietario, paciente, date(2026, 12, 5))

    fallecido = marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 5))

    assert fallecido.fecha_fallecimiento == date(2026, 12, 5)


def test_un_registro_anulado_no_impide_marcar_fallecido(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    vacuna = _vacunar(db_session, propietario, paciente, date(2026, 12, 5))
    anular_vacuna(db_session, propietario, vacuna.id, "Cargada por error")

    fallecido = marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))

    assert fallecido.fallecido is True


def test_desmarcar_fallecido_nunca_se_rechaza_por_registros(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _vacunar(db_session, propietario, paciente, date(2026, 12, 5))
    marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 5))

    corregido = marcar_fallecido(db_session, propietario, paciente.id, fallecido=False)

    assert corregido.fallecido is False


@pytest.mark.parametrize(
    "registrar",
    [
        lambda s, a, p: registrar_antirrabica(
            s,
            a,
            p.id,
            DatosAntirrabica(
                marca_comercial="Rabisin",
                principio_activo="Virus inactivado",
                fecha_administracion=date(2026, 12, 5),
                dosis="1 ml",
            ),
        ),
        lambda s, a, p: registrar_desparasitacion(
            s,
            a,
            p.id,
            DatosDesparasitacion(
                tipo=TipoDesparasitacion.EXTERNA,
                marca_comercial="Bravecto",
                principio_activo="Fluralaner",
                fecha_administracion=date(2026, 12, 5),
                dosis="1 comprimido",
            ),
        ),
    ],
    ids=["antirrabica", "desparasitacion"],
)
def test_cada_tipo_de_registro_cuenta_para_el_fallecimiento(
    db_session: Session, propietario: Usuario, paciente: Paciente, registrar
) -> None:
    registrar(db_session, propietario, paciente)

    with pytest.raises(OperacionNoPermitida):
        marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))


def test_nacimiento_posterior_a_un_registro_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _vacunar(db_session, propietario, paciente, date(2021, 1, 1))
    datos = FIRULAIS.model_copy(update={"fecha_nacimiento": date(2021, 1, 2)})

    with pytest.raises(DatosInvalidos, match="anteriores a la fecha de nacimiento"):
        editar_paciente(db_session, propietario, paciente.id, datos)

    assert paciente.fecha_nacimiento == date(2020, 3, 15)


def test_nacimiento_el_mismo_dia_del_primer_registro_se_permite(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _vacunar(db_session, propietario, paciente, date(2021, 1, 1))
    datos = FIRULAIS.model_copy(update={"fecha_nacimiento": date(2021, 1, 1)})

    editado = editar_paciente(db_session, propietario, paciente.id, datos)

    assert editado.fecha_nacimiento == date(2021, 1, 1)


# --- Coherencia con las consultas ---


def _consultar(session: Session, actor: Usuario, paciente: Paciente, fecha: date):
    datos = DatosConsulta(fecha_consulta=fecha, veterinario_id=actor.id, motivo_consulta="Control")
    return registrar_consulta(session, actor, paciente.id, datos)


def test_marcar_fallecido_antes_de_una_consulta_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _consultar(db_session, propietario, paciente, date(2026, 12, 5))

    with pytest.raises(OperacionNoPermitida, match="posteriores a la fecha de fallecimiento"):
        marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))


def test_marcar_fallecido_antes_de_una_consulta_anulada_esta_permitido(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    consulta = _consultar(db_session, propietario, paciente, date(2026, 12, 5))
    anular_consulta(db_session, propietario, consulta.id, "Paciente equivocado")

    fallecido = marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))

    assert fallecido.fallecido is True


def test_editar_paciente_nacimiento_posterior_a_una_consulta_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _consultar(db_session, propietario, paciente, date(2021, 1, 10))
    datos = FIRULAIS.model_copy(update={"fecha_nacimiento": date(2021, 2, 1)})

    with pytest.raises(DatosInvalidos, match="anteriores a la fecha de nacimiento"):
        editar_paciente(db_session, propietario, paciente.id, datos)


# --- Coherencia con los estudios ---


def _estudiar(session: Session, actor: Usuario, paciente: Paciente, fecha: date):
    datos = DatosEstudio(tipo=TipoEstudio.LABORATORIO, fecha=fecha, descripcion="Hemograma")
    return registrar_estudio(session, actor, paciente.id, datos)


def test_marcar_fallecido_antes_de_un_estudio_lanza_operacion_no_permitida(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _estudiar(db_session, propietario, paciente, date(2026, 12, 5))

    with pytest.raises(OperacionNoPermitida, match="posteriores a la fecha de fallecimiento"):
        marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))


def test_marcar_fallecido_antes_de_un_estudio_anulado_esta_permitido(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    estudio = _estudiar(db_session, propietario, paciente, date(2026, 12, 5))
    anular_estudio(db_session, propietario, estudio.id, "Paciente equivocado")

    fallecido = marcar_fallecido(db_session, propietario, paciente.id, fecha=date(2026, 12, 1))

    assert fallecido.fallecido is True


def test_editar_paciente_nacimiento_posterior_a_un_estudio_lanza_datos_invalidos(
    db_session: Session, propietario: Usuario, paciente: Paciente
) -> None:
    _estudiar(db_session, propietario, paciente, date(2021, 1, 10))
    datos = FIRULAIS.model_copy(update={"fecha_nacimiento": date(2021, 2, 1)})

    with pytest.raises(DatosInvalidos, match="anteriores a la fecha de nacimiento"):
        editar_paciente(db_session, propietario, paciente.id, datos)
