"""Cómo se presentan los usuarios, los clientes y los animales en pantalla."""

from datetime import date
from decimal import Decimal

from docvet.auth.permisos import Permiso
from docvet.db.mixins import AnuladoMixin
from docvet.models.cliente import Cliente
from docvet.models.clinica import Consulta
from docvet.models.paciente import Paciente, Sexo
from docvet.models.usuario import Usuario
from docvet.services.edad import Edad

# Colores oscuros: el nombre del usuario va en blanco encima.
PALETA: tuple[str, ...] = (
    "#2e7d5b",  # verde
    "#3b5ba5",  # azul
    "#8e3b8a",  # violeta
    "#b3541e",  # naranja tostado
    "#00727a",  # verde azulado
    "#a12d4b",  # bordó
    "#5a6b1f",  # oliva
    "#4a4e69",  # gris pizarra
)

ETIQUETAS_PERMISO: dict[Permiso, str] = {
    Permiso.CLIENTES_EDITAR: "Editar clientes",
    Permiso.PACIENTES_EDITAR: "Editar animales",
    Permiso.SANIDAD_EDITAR: "Cargar y editar sanidad",
    Permiso.CLINICA_EDITAR: "Cargar y editar consultas",
    Permiso.ESTUDIOS_EDITAR: "Cargar y editar estudios",
    Permiso.REGISTROS_ANULAR: "Anular registros",
}


def color_de_usuario(usuario_id: int) -> str:
    return PALETA[usuario_id % len(PALETA)]


def rol_de(usuario: Usuario) -> str:
    if usuario.es_propietario:
        return "Propietario"
    if usuario.es_veterinario:
        return "Veterinario"
    return "Usuario"


def sin_atajo(texto: str) -> str:
    """Escapa «&», que en títulos de pestañas y botones Qt toma como atajo de teclado."""
    return texto.replace("&", "&&")


def formatear_fecha(fecha: date) -> str:
    return fecha.strftime("%d/%m/%Y")


def formatear_decimal(valor: Decimal) -> str:
    """Con coma y sin ceros de más."""
    return f"{valor.normalize():f}".replace(".", ",")


def resumir(texto: str, largo: int = 80) -> str:
    """El primer renglón, cortado con «…» si falta algo."""
    texto = texto.strip()
    renglon = texto.split("\n", 1)[0].rstrip()
    if renglon == texto and len(texto) <= largo:
        return texto
    return renglon[: largo - 1].rstrip() + "…"


def texto_anulacion(registro: AnuladoMixin) -> str:
    """Cuándo y por qué se anuló; vacío si no está anulado."""
    if not registro.anulado or registro.anulado_at is None:
        return ""
    fecha = formatear_fecha(registro.anulado_at.astimezone().date())
    return f"Anulado el {fecha}: {registro.motivo_anulacion}"


def texto_consulta(consulta: Consulta) -> str:
    """Una consulta en un renglón: «10/12/2026 · Vómitos»."""
    texto = f"{formatear_fecha(consulta.fecha_consulta)} · {resumir(consulta.motivo_consulta)}"
    return f"{texto} (anulada)" if consulta.anulado else texto


def nombre_cliente(cliente: Cliente) -> str:
    return f"{cliente.apellido}, {cliente.nombre}"


def describir_edad(edad: Edad | None) -> str:
    if edad is None:
        return "Edad desconocida"
    partes = []
    if edad.anios:
        partes.append(f"{edad.anios} {'año' if edad.anios == 1 else 'años'}")
    if edad.meses:
        partes.append(f"{edad.meses} {'mes' if edad.meses == 1 else 'meses'}")
    return " ".join(partes) or "Menos de 1 mes"


def describir_sexo(sexo: Sexo, castrado: bool | None) -> str:
    """``castrado`` en ``None`` es que no se sabe: no se menciona."""
    if sexo is Sexo.DESCONOCIDO:
        texto, separador, terminacion = "Sexo desconocido", ", ", "o"
    elif sexo is Sexo.HEMBRA:
        texto, separador, terminacion = "Hembra", " ", "a"
    else:
        texto, separador, terminacion = "Macho", " ", "o"
    if castrado is None:
        return texto
    return f"{texto}{separador}{'castrad' if castrado else 'enter'}{terminacion}"


def estado_paciente(paciente: Paciente) -> str:
    """Las marcas del encabezado; vacío si el animal está activo y vivo."""
    marcas = []
    if paciente.fallecido and paciente.fecha_fallecimiento is not None:
        marcas.append(f"FALLECIDO ({formatear_fecha(paciente.fecha_fallecimiento)})")
    if not paciente.activo:
        marcas.append("DADO DE BAJA")
    return " · ".join(marcas)
