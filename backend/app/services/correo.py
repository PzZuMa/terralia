"""Servicio de correo saliente por SMTP.

El envío es **opcional**: sin ``SMTP_HOST`` o sin un remitente válido, cualquier
llamada responde 503 ``EMAIL_NO_CONFIGURADO`` y el resto de la aplicación sigue
funcionando. La configuración se lee del entorno en cada envío (con respaldo en
``settings``) para que los tests y los despliegues puedan cambiarla sin
reconstruir la imagen.

Características:

* **Seguridad**: STARTTLS (587) o SSL implícito (465), autenticación opcional,
  verificación de certificados activada por defecto y modo ``none`` reservado
  para un relay local de confianza.
* **Contenido**: cuerpo de texto y/o HTML, versiones alternativas automáticas,
  adjuntos en memoria o desde fichero, adjuntos inline con ``Content-ID``,
  ``Cc``/``Bcc``, ``Reply-To`` y cabeceras adicionales saneadas.
* **Robustez**: timeouts, reintentos con espera exponencial solo para fallos
  transitorios y traducción de los rechazos permanentes a códigos estables.
* **Privacidad**: nunca se registran cuerpos, destinatarios completos, usuario
  ni contraseña; los logs solo llevan conteos y tipo de error.
* **Plantillas**: Jinja2 con autoescape desde ``app/templates/email``.

Uso típico::

    from app.services import correo

    correo.enviar(
        "cliente@example.com",
        "Presupuesto disponible",
        texto="Adjuntamos el presupuesto solicitado.",
        html="<p>Adjuntamos el presupuesto solicitado.</p>",
        adjuntos=[correo.Adjunto.desde_fichero("presupuesto.pdf")],
    )

Los códigos de error estables son ``EMAIL_NO_CONFIGURADO`` (503),
``EMAIL_INVALIDO`` (422), ``EMAIL_PLANTILLA_NO_EXISTE`` (422),
``EMAIL_PLANTILLA_INVALIDA`` (422), ``EMAIL_ADJUNTO_NO_EXISTE`` (422),
``EMAIL_ADJUNTO_DEMASIADO_GRANDE`` (413), ``EMAIL_AUTENTICACION`` (502),
``EMAIL_RECHAZADO`` (502), ``EMAIL_TLS`` (502) y ``EMAIL_NO_DISPONIBLE`` (503).
"""

from __future__ import annotations

import asyncio
import logging
import mimetypes
import os
import re
import smtplib
import ssl
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Literal

from jinja2 import (
    Environment,
    FileSystemLoader,
    StrictUndefined,
    TemplateError,
    TemplateNotFound,
    select_autoescape,
)

from app.config import settings
from app.core.errores import ErrorApi

logger = logging.getLogger(__name__)

MAX_ASUNTO = 255
MAX_NOMBRE_ADJUNTO = 255
MAX_ADJUNTO_BYTES = 20 * 1024 * 1024
MAX_TOTAL_ADJUNTOS_BYTES = 25 * 1024 * 1024
MAX_DESTINATARIOS = 100
MAX_REINTENTOS = 5
MAX_TIMEOUT = 300.0

RUTA_PLANTILLAS = Path(__file__).resolve().parents[1] / "templates" / "email"

_RE_EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
_RE_CABECERA = re.compile(r"^[A-Za-z0-9-]{1,78}$")
_CABECERAS_RESERVADAS = {
    "bcc",
    "cc",
    "content-type",
    "date",
    "from",
    "message-id",
    "mime-version",
    "reply-to",
    "subject",
    "to",
}


@dataclass(frozen=True)
class ConfigCorreo:
    """Configuración efectiva de un envío."""

    host: str
    puerto: int
    usuario: str | None
    password: str | None
    remitente: str
    nombre_remitente: str
    reply_to: str | None
    seguridad: Literal["starttls", "ssl", "none"]
    timeout: float
    verificar_certificados: bool
    reintentos: int
    espera_reintento: float
    max_destinatarios: int = MAX_DESTINATARIOS


@dataclass(frozen=True)
class Adjunto:
    """Fichero que viaja con el mensaje.

    ``inline=True`` requiere ``content_id`` para poder referenciarlo desde el
    HTML como ``<img src="cid:...">``.
    """

    nombre: str
    contenido: bytes
    mime: str | None = None
    inline: bool = False
    content_id: str | None = None

    @classmethod
    def desde_fichero(
        cls,
        ruta: str | Path,
        *,
        nombre: str | None = None,
        mime: str | None = None,
        inline: bool = False,
        content_id: str | None = None,
    ) -> Adjunto:
        camino = Path(ruta)
        if not camino.is_file():
            raise ErrorApi(
                422,
                "EMAIL_ADJUNTO_NO_EXISTE",
                f"No existe el adjunto indicado: {camino.name}.",
            )
        if camino.stat().st_size > MAX_ADJUNTO_BYTES:
            raise ErrorApi(
                413,
                "EMAIL_ADJUNTO_DEMASIADO_GRANDE",
                f"El adjunto {camino.name} supera el límite de 20 MB.",
            )
        return cls(
            nombre=nombre or camino.name,
            contenido=camino.read_bytes(),
            mime=mime or mimetypes.guess_type(camino.name)[0],
            inline=inline,
            content_id=content_id,
        )


@dataclass(frozen=True)
class ResultadoEnvio:
    """Resumen de un envío entregado al servidor SMTP."""

    mensaje_id: str
    asunto: str
    destinatarios: tuple[str, ...]
    intentos: int
    duracion_ms: int


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------


def _env(nombre: str, defecto: str | None = None) -> str | None:
    """Entorno primero y ``settings`` después; vacío equivale a no definido."""
    crudo = os.environ.get(nombre)
    if crudo is not None and crudo.strip():
        return crudo.strip()
    valor = getattr(settings, nombre, None)
    if valor is None:
        return defecto
    texto = str(valor).strip()
    return texto or defecto


def _bool_env(nombre: str, defecto: bool) -> bool:
    valor = _env(nombre)
    if valor is None:
        return defecto
    normalizado = valor.lower()
    if normalizado in {"1", "true", "yes", "on", "si", "sí"}:
        return True
    if normalizado in {"0", "false", "no", "off"}:
        return False
    return defecto


def _int_env(nombre: str, defecto: int, *, minimo: int = 0, maximo: int | None = None) -> int:
    valor = _env(nombre)
    if valor is None:
        return defecto
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return defecto
    if numero < minimo:
        return defecto
    if maximo is not None and numero > maximo:
        return maximo
    return numero


def _float_env(
    nombre: str,
    defecto: float,
    *,
    minimo: float = 0.0,
    maximo: float | None = None,
) -> float:
    valor = _env(nombre)
    if valor is None:
        return defecto
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return defecto
    if numero < minimo:
        return defecto
    if maximo is not None and numero > maximo:
        return maximo
    return numero


def _email_valido(direccion: str) -> bool:
    return bool(_RE_EMAIL.fullmatch(direccion.strip()))


def _sanear_texto(valor: str, maximo: int, campo: str) -> str:
    """Elimina CR/LF (inyección de cabeceras) y normaliza espacios."""
    limpio = " ".join(str(valor).replace("\r", " ").replace("\n", " ").split())
    if not limpio:
        raise ErrorApi(422, "EMAIL_INVALIDO", f"{campo} no puede estar vacío.")
    if len(limpio) > maximo:
        raise ErrorApi(
            422,
            "EMAIL_INVALIDO",
            f"{campo} no puede superar {maximo} caracteres.",
        )
    return limpio


def configuracion_correo() -> ConfigCorreo | None:
    """Configuración efectiva o ``None`` si falta algo imprescindible.

    Se lee en cada llamada para no cachear credenciales ni impedir que los
    tests y los despliegues cambien el entorno en caliente.
    """
    host = _env("SMTP_HOST")
    remitente = _env("SMTP_FROM_EMAIL") or _env("SMTP_USER")
    if not host or not remitente:
        return None
    host = host.strip().lower()
    if any(caracter in host for caracter in "/ @,;"):
        return None
    if not _email_valido(remitente):
        return None

    seguridad = (_env("SMTP_SECURITY", "starttls") or "").lower()
    seguridad = {"tls": "starttls"}.get(seguridad, seguridad)
    if seguridad not in {"starttls", "ssl", "none"}:
        return None
    puerto = _int_env(
        "SMTP_PORT",
        465 if seguridad == "ssl" else 587,
        minimo=1,
        maximo=65535,
    )
    if not 1 <= puerto <= 65535:
        return None

    reply_to = _env("SMTP_REPLY_TO")
    if reply_to is not None and not _email_valido(reply_to):
        return None

    nombre_remitente = (
        " ".join(
            (_env("SMTP_FROM_NAME", "Terralia") or "Terralia")
            .replace("\r", " ")
            .replace("\n", " ")
            .split()
        )
        or "Terralia"
    )
    if len(nombre_remitente) > 200:
        nombre_remitente = nombre_remitente[:200]
    return ConfigCorreo(
        host=host,
        puerto=puerto,
        usuario=_env("SMTP_USER"),
        password=_env("SMTP_PASSWORD"),
        remitente=remitente,
        nombre_remitente=nombre_remitente,
        reply_to=reply_to,
        seguridad=seguridad,  # type: ignore[arg-type]
        timeout=_float_env("SMTP_TIMEOUT", 20.0, minimo=1.0, maximo=MAX_TIMEOUT),
        verificar_certificados=_bool_env("SMTP_VERIFY_CERTS", True),
        reintentos=_int_env("SMTP_REINTENTOS", 2, minimo=0, maximo=MAX_REINTENTOS),
        espera_reintento=_float_env("SMTP_ESPERA_REINTENTO", 1.0, minimo=0.0, maximo=60.0),
        max_destinatarios=_int_env(
            "SMTP_MAX_DESTINATARIOS",
            MAX_DESTINATARIOS,
            minimo=1,
            maximo=1000,
        ),
    )


def estado() -> dict[str, object]:
    """Estado seguro para CLI y diagnósticos: nunca incluye credenciales."""
    config = configuracion_correo()
    if config is None:
        return {
            "configurado": False,
            "detalle": (
                "Define SMTP_HOST y SMTP_FROM_EMAIL (o SMTP_USER) para activar el envío de correo."
            ),
        }
    return {
        "configurado": True,
        "host": config.host,
        "puerto": config.puerto,
        "seguridad": config.seguridad,
        "remitente": config.remitente,
        "nombre_remitente": config.nombre_remitente,
        "reintentos": config.reintentos,
        "verificar_certificados": config.verificar_certificados,
    }


def _sin_configuracion() -> ErrorApi:
    return ErrorApi(
        503,
        "EMAIL_NO_CONFIGURADO",
        "El correo saliente no está configurado (SMTP_HOST y remitente).",
    )


# ---------------------------------------------------------------------------
# Plantillas
# ---------------------------------------------------------------------------


_ENTORNO: Environment | None = None


def _entorno() -> Environment:
    global _ENTORNO
    if _ENTORNO is None:
        _ENTORNO = Environment(
            loader=FileSystemLoader(str(RUTA_PLANTILLAS)),
            autoescape=select_autoescape(("html", "htm", "xml")),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )
    return _ENTORNO


def renderizar_plantilla(nombre: str, contexto: Mapping[str, Any]) -> str:
    """Renderiza una plantilla de ``app/templates/email`` con autoescape."""
    try:
        return _entorno().get_template(nombre).render(**dict(contexto))
    except TemplateNotFound:
        raise ErrorApi(
            422,
            "EMAIL_PLANTILLA_NO_EXISTE",
            f"No existe la plantilla de correo {nombre}.",
        ) from None
    except TemplateError:
        raise ErrorApi(
            422,
            "EMAIL_PLANTILLA_INVALIDA",
            f"La plantilla de correo {nombre} no se pudo renderizar.",
        ) from None


class _ExtractorTexto(HTMLParser):
    """Convierte HTML en texto legible para la versión alternativa."""

    _BLOQUES = {
        "address",
        "article",
        "aside",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "nav",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._partes: list[str] = []
        self._ignorar = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._ignorar += 1
        elif tag in self._BLOQUES:
            self._partes.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self._ignorar = max(0, self._ignorar - 1)
        elif tag in self._BLOQUES:
            self._partes.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._ignorar:
            self._partes.append(data)

    def texto(self) -> str:
        lineas = [" ".join(linea.split()) for linea in "".join(self._partes).splitlines()]
        return "\n".join(linea for linea in lineas if linea).strip()


def html_a_texto(html: str) -> str:
    """Versión de texto de un HTML, sin scripts ni estilos."""
    extractor = _ExtractorTexto()
    extractor.feed(html)
    extractor.close()
    return extractor.texto()


# ---------------------------------------------------------------------------
# Construcción del mensaje
# ---------------------------------------------------------------------------


def _normalizar_destinatarios(
    valor: str | Iterable[str] | None,
    campo: str,
) -> list[str]:
    if valor is None:
        return []
    bruto: list[str]
    if isinstance(valor, str):
        bruto = [valor]
    else:
        bruto = [str(item) for item in valor]

    salida: list[str] = []
    vistos: set[str] = set()
    for item in bruto:
        for parte in item.split(","):
            direccion = parte.strip()
            if not direccion:
                continue
            if not _email_valido(direccion):
                raise ErrorApi(
                    422,
                    "EMAIL_INVALIDO",
                    f"{campo} contiene una dirección no válida: {direccion[:120]}.",
                )
            clave = direccion.lower()
            if clave not in vistos:
                vistos.add(clave)
                salida.append(direccion)
    return salida


def _normalizar_adjuntos(
    adjuntos: Sequence[Adjunto | str | Path] | None,
) -> list[Adjunto]:
    salida: list[Adjunto] = []
    total = 0
    for adjunto in adjuntos or ():
        if isinstance(adjunto, Adjunto):
            actual = adjunto
        else:
            actual = Adjunto.desde_fichero(adjunto)
        nombre = Path(actual.nombre).name.replace("\r", "").replace("\n", "").strip()
        if not nombre:
            nombre = "adjunto"
        if len(nombre) > MAX_NOMBRE_ADJUNTO:
            nombre = nombre[-MAX_NOMBRE_ADJUNTO:]
        if len(actual.contenido) > MAX_ADJUNTO_BYTES:
            raise ErrorApi(
                413,
                "EMAIL_ADJUNTO_DEMASIADO_GRANDE",
                f"El adjunto {nombre} supera el límite de 20 MB.",
            )
        total += len(actual.contenido)
        if total > MAX_TOTAL_ADJUNTOS_BYTES:
            raise ErrorApi(
                413,
                "EMAIL_ADJUNTO_DEMASIADO_GRANDE",
                "El conjunto de adjuntos supera el límite de 25 MB.",
            )
        salida.append(
            Adjunto(
                nombre=nombre,
                contenido=bytes(actual.contenido),
                mime=actual.mime,
                inline=actual.inline,
                content_id=actual.content_id,
            )
        )
    return salida


def _tipo_mime(adjunto: Adjunto) -> tuple[str, str]:
    tipo = adjunto.mime
    if not tipo or "/" not in tipo:
        tipo = mimetypes.guess_type(adjunto.nombre)[0] or "application/octet-stream"
    principal, _, sub = tipo.partition("/")
    if not principal or not sub:
        return "application", "octet-stream"
    return principal, sub


def _cabeceras_extra(cabeceras: Mapping[str, str] | None) -> dict[str, str]:
    salida: dict[str, str] = {}
    for nombre, valor in (cabeceras or {}).items():
        if not _RE_CABECERA.fullmatch(nombre):
            raise ErrorApi(422, "EMAIL_INVALIDO", f"Cabecera no válida: {nombre}.")
        if nombre.lower() in _CABECERAS_RESERVADAS:
            raise ErrorApi(
                422,
                "EMAIL_INVALIDO",
                f"La cabecera {nombre} la controla el servicio de correo.",
            )
        salida[nombre] = _sanear_texto(str(valor), 998, f"cabecera {nombre}")
    return salida


def _construir_mensaje(
    config: ConfigCorreo,
    *,
    destinatarios: list[str],
    asunto: str,
    texto: str | None,
    html: str | None,
    cc: list[str],
    bcc: list[str],
    reply_to: str | None,
    adjuntos: list[Adjunto],
    cabeceras: Mapping[str, str] | None,
) -> tuple[EmailMessage, list[str], str]:
    if not texto and not html:
        raise ErrorApi(
            422,
            "EMAIL_INVALIDO",
            "El mensaje necesita un cuerpo de texto o HTML.",
        )
    if not texto:
        texto = html_a_texto(html or "")
    if not texto:
        texto = "Este mensaje requiere un cliente compatible con HTML."

    todos: list[str] = []
    vistos: set[str] = set()
    for direccion in [*destinatarios, *cc, *bcc]:
        clave = direccion.lower()
        if clave not in vistos:
            vistos.add(clave)
            todos.append(direccion)
    if not todos:
        raise ErrorApi(422, "EMAIL_INVALIDO", "Falta al menos un destinatario.")
    if len(todos) > config.max_destinatarios:
        raise ErrorApi(
            422,
            "EMAIL_INVALIDO",
            f"El mensaje supera el límite de {config.max_destinatarios} destinatarios.",
        )

    mensaje = EmailMessage()
    remitente = (
        Address(display_name=config.nombre_remitente, addr_spec=config.remitente)
        if config.nombre_remitente
        else config.remitente
    )
    mensaje["From"] = remitente
    mensaje["To"] = ", ".join(destinatarios)
    if cc:
        mensaje["Cc"] = ", ".join(cc)
    if reply_to:
        mensaje["Reply-To"] = reply_to
    mensaje["Subject"] = asunto
    mensaje["Date"] = formatdate(localtime=False)
    dominio = config.remitente.rsplit("@", 1)[-1] or None
    mensaje_id = make_msgid(domain=dominio)
    mensaje["Message-ID"] = mensaje_id

    for nombre, valor in _cabeceras_extra(cabeceras).items():
        mensaje[nombre] = valor

    mensaje.set_content(texto, subtype="plain", charset="utf-8")
    if html:
        mensaje.add_alternative(html, subtype="html", charset="utf-8")

    for adjunto in adjuntos:
        principal, sub = _tipo_mime(adjunto)
        mensaje.add_attachment(
            adjunto.contenido,
            maintype=principal,
            subtype=sub,
            filename=adjunto.nombre,
        )
        if adjunto.inline:
            parte = mensaje.get_payload()[-1]
            parte.set_content_disposition("inline", disposition_params={"filename": adjunto.nombre})
            if adjunto.content_id:
                parte["Content-ID"] = f"<{adjunto.content_id}>"

    return mensaje, todos, mensaje_id


# ---------------------------------------------------------------------------
# Transporte SMTP
# ---------------------------------------------------------------------------


def _contexto_ssl(config: ConfigCorreo) -> ssl.SSLContext:
    contexto = ssl.create_default_context()
    if not config.verificar_certificados:
        contexto.check_hostname = False
        contexto.verify_mode = ssl.CERT_NONE
    return contexto


def _conectar(config: ConfigCorreo) -> smtplib.SMTP:
    if config.seguridad == "ssl":
        return smtplib.SMTP_SSL(
            config.host,
            config.puerto,
            timeout=config.timeout,
            context=_contexto_ssl(config),
        )
    return smtplib.SMTP(config.host, config.puerto, timeout=config.timeout)


def _intento(config: ConfigCorreo, mensaje: EmailMessage, destinos: list[str]) -> None:
    with _conectar(config) as cliente:
        cliente.ehlo()
        if config.seguridad == "starttls":
            cliente.starttls(context=_contexto_ssl(config))
            cliente.ehlo()
        if config.usuario:
            cliente.login(config.usuario, config.password or "")
        cliente.send_message(
            mensaje,
            from_addr=config.remitente,
            to_addrs=destinos,
        )


def _error_permanente(exc: BaseException) -> ErrorApi | None:
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return ErrorApi(
            502,
            "EMAIL_AUTENTICACION",
            "El servidor de correo rechazó las credenciales configuradas.",
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return ErrorApi(
            502,
            "EMAIL_RECHAZADO",
            "El servidor de correo rechazó algún destinatario.",
        )
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return ErrorApi(
            502,
            "EMAIL_RECHAZADO",
            "El servidor de correo rechazó el remitente configurado.",
        )
    if isinstance(exc, smtplib.SMTPNotSupportedError):
        return ErrorApi(
            502,
            "EMAIL_TLS",
            "El servidor de correo no admite el modo de seguridad configurado.",
        )
    if isinstance(exc, smtplib.SMTPResponseException):
        codigo = int(getattr(exc, "smtp_code", 0) or 0)
        if 500 <= codigo < 600:
            return ErrorApi(
                502,
                "EMAIL_RECHAZADO",
                f"El servidor de correo rechazó el mensaje ({codigo}).",
            )
    return None


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------


def enviar(
    destinatarios: str | Iterable[str],
    asunto: str,
    *,
    texto: str | None = None,
    html: str | None = None,
    cc: str | Iterable[str] | None = None,
    bcc: str | Iterable[str] | None = None,
    reply_to: str | None = None,
    adjuntos: Sequence[Adjunto | str | Path] | None = None,
    cabeceras: Mapping[str, str] | None = None,
    config: ConfigCorreo | None = None,
) -> ResultadoEnvio:
    """Envía un correo y devuelve el resumen del primer intento correcto.

    ``adjuntos`` acepta :class:`Adjunto` o rutas de fichero. Los destinatarios
    pueden llegar como cadena, lista o cadena separada por comas.
    """
    inicio = time.monotonic()
    config = config or configuracion_correo()
    if config is None:
        raise _sin_configuracion()

    asunto_limpio = _sanear_texto(asunto, MAX_ASUNTO, "asunto")
    destino = _normalizar_destinatarios(destinatarios, "destinatarios")
    copia = _normalizar_destinatarios(cc, "cc")
    copia_oculta = _normalizar_destinatarios(bcc, "bcc")
    if reply_to is not None:
        reply_to = reply_to.strip()
        if not _email_valido(reply_to):
            raise ErrorApi(422, "EMAIL_INVALIDO", "Reply-To no es una dirección válida.")

    mensaje, todos, mensaje_id = _construir_mensaje(
        config,
        destinatarios=destino,
        asunto=asunto_limpio,
        texto=texto,
        html=html,
        cc=copia,
        bcc=copia_oculta,
        reply_to=reply_to,
        adjuntos=_normalizar_adjuntos(adjuntos),
        cabeceras=cabeceras,
    )

    intentos_totales = config.reintentos + 1
    ultimo_error: BaseException | None = None
    for intento in range(1, intentos_totales + 1):
        try:
            _intento(config, mensaje, todos)
        except ErrorApi:
            raise
        except ssl.SSLError:
            raise ErrorApi(
                502,
                "EMAIL_TLS",
                "No se pudo establecer la conexión segura con el servidor de correo.",
            ) from None
        except (smtplib.SMTPException, OSError) as exc:
            permanente = _error_permanente(exc)
            if permanente is not None:
                raise permanente from None
            ultimo_error = exc
            logger.warning(
                "Fallo transitorio de correo (intento %s/%s): %s",
                intento,
                intentos_totales,
                type(exc).__name__,
            )
            if intento < intentos_totales and config.espera_reintento > 0:
                time.sleep(config.espera_reintento * (2 ** (intento - 1)))
        else:
            duracion_ms = int((time.monotonic() - inicio) * 1000)
            logger.info(
                "Correo enviado (destinatarios=%s, intentos=%s, duracion_ms=%s)",
                len(todos),
                intento,
                duracion_ms,
            )
            return ResultadoEnvio(
                mensaje_id=mensaje_id,
                asunto=asunto_limpio,
                destinatarios=tuple(todos),
                intentos=intento,
                duracion_ms=duracion_ms,
            )

    logger.warning(
        "Correo no entregado tras %s intentos: %s",
        intentos_totales,
        type(ultimo_error).__name__ if ultimo_error is not None else "desconocido",
    )
    raise ErrorApi(
        503,
        "EMAIL_NO_DISPONIBLE",
        "No se pudo conectar con el servidor de correo.",
    )


async def enviar_async(
    destinatarios: str | Iterable[str],
    asunto: str,
    **kwargs: Any,
) -> ResultadoEnvio:
    """Variante asíncrona: el SMTP es bloqueante y se ejecuta en un hilo."""
    return await asyncio.to_thread(enviar, destinatarios, asunto, **kwargs)


def enviar_plantilla(
    plantilla: str,
    contexto: Mapping[str, Any],
    *,
    destinatarios: str | Iterable[str],
    asunto: str,
    plantilla_texto: str | None = None,
    cc: str | Iterable[str] | None = None,
    bcc: str | Iterable[str] | None = None,
    reply_to: str | None = None,
    adjuntos: Sequence[Adjunto | str | Path] | None = None,
    cabeceras: Mapping[str, str] | None = None,
    config: ConfigCorreo | None = None,
) -> ResultadoEnvio:
    """Renderiza HTML (y opcionalmente texto) y envía el mensaje."""
    html = renderizar_plantilla(plantilla, contexto)
    texto = renderizar_plantilla(plantilla_texto, contexto) if plantilla_texto is not None else None
    return enviar(
        destinatarios,
        asunto,
        texto=texto,
        html=html,
        cc=cc,
        bcc=bcc,
        reply_to=reply_to,
        adjuntos=adjuntos,
        cabeceras=cabeceras,
        config=config,
    )


async def enviar_plantilla_async(
    plantilla: str,
    contexto: Mapping[str, Any],
    **kwargs: Any,
) -> ResultadoEnvio:
    """Variante asíncrona de :func:`enviar_plantilla`."""
    return await asyncio.to_thread(enviar_plantilla, plantilla, contexto, **kwargs)
