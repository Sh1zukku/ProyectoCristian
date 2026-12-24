"""Errores de negocio de DocVet. La interfaz los muestra al usuario."""


class DocVetError(Exception):
    """Base de los errores de negocio."""


class PermisoDenegado(DocVetError):
    """El usuario no tiene permiso para la operación."""


class CredencialesInvalidas(DocVetError):
    """Usuario o contraseña incorrectos, o usuario dado de baja."""


class PrimerArranqueYaRealizado(DocVetError):
    """Ya existen usuarios: no se puede volver a crear el propietario inicial."""


class UsuarioDuplicado(DocVetError):
    """Ya existe un usuario con ese nombre de usuario."""


class NoEncontrado(DocVetError):
    """El registro pedido no existe."""


class DatosInvalidos(DocVetError):
    """Los datos recibidos no son válidos."""


class OperacionNoPermitida(DocVetError):
    """La operación dejaría el sistema en un estado inválido."""


class ClienteDuplicado(DocVetError):
    """Ya existe un cliente con ese DNI/CUIT."""


class ClienteSinRecordatorios(DocVetError):
    """El cliente no aceptó recordatorios por ningún canal."""


class ConsultaModificada(DocVetError):
    """Otra persona modificó la consulta mientras se la editaba."""


class EstudioModificado(DocVetError):
    """Otra persona modificó el estudio mientras se lo editaba o movía."""


class AdjuntoCorrupto(DocVetError):
    """El contenido guardado de un adjunto no coincide con su hash."""


class ErrorDeCorreo(DocVetError):
    """No se pudo hablar con el script de Gmail que envía los recordatorios."""


class ScriptDesactualizado(ErrorDeCorreo):
    """El script de Gmail instalado es de una versión que no conoce el pedido."""


class ErrorDeRespaldo(DocVetError):
    """Falló una copia de seguridad o su restauración. El mensaje nunca lleva la contraseña."""


class CopiaDemasiadoGrande(ErrorDeRespaldo):
    """La copia no entra en un pedido al script de Google."""


class ErrorDeArranque(Exception):
    """La app no puede arrancar; el mensaje está listo para mostrar."""
