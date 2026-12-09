"""Tests del servicio de correo saliente.

No se abre ninguna conexión real: ``smtplib`` se sustituye por un doble que
captura el ``EmailMessage`` construido. Se cubren configuración, contenido,
adjuntos, saneado, errores estables, reintentos y plantillas.
"""

from __future__ import annotations

import asyncio
import smtplib

import pytest

from app.core.errores import ErrorApi
from app.services import correo


class SMTPFalso:
    instancias: list[SMTPFalso] = []
    fallar: int = 0

    def __init__(self, host, port, timeout=None, context=None, **_kwargs):
        self.host = host
        self.puerto = port
        self.timeout = timeout
        self.context = context
        self.starttls_llamado = False
        self.login_llamado: tuple[str, str] | None = None
        self.mensaje = None
        self.remitente = None
        self.destinos: list[str] = []
        self.cerrado = False
        self.ehlo_llamadas = 0
        SMTPFalso.instancias.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.cerrar()

    def ehlo(self):
        self.ehlo_llamadas += 1

    def starttls(self, context=None):
        self.starttls_llamado = True
        self.context = context

    def login(self, usuario, password):
        self.login_llamado = (usuario, password)

    def send_message(self, mensaje, from_addr=None, to_addrs=None):
        if SMTPFalso.fallar > 0:
            SMTPFalso.fallar -= 1
            raise smtplib.SMTPServerDisconnected("corte simulado")
        self.mensaje = mensaje
        self.remitente = from_addr
        self.destinos = list(to_addrs or [])

    def quit(self):
        self.cerrado = True

    def cerrar(self):
        self.cerrado = True


@pytest.fixture
def smtp_falso(monkeypatch):
    SMTPFalso.instancias.clear()
    SMTPFalso.fallar = 0
    monkeypatch.setattr(correo.smtplib, "SMTP", SMTPFalso)
    monkeypatch.setattr(correo.smtplib, "SMTP_SSL", SMTPFalso)
    return SMTPFalso


def _config(**cambios) -> correo.ConfigCorreo:
    datos = {
        "host": "smtp.test",
        "puerto": 587,
        "usuario": None,
        "password": None,
        "remitente": "no-reply@terralia.test",
        "nombre_remitente": "Terralia",
        "reply_to": None,
        "seguridad": "starttls",
        "timeout": 2.0,
        "verificar_certificados": True,
        "reintentos": 1,
        "espera_reintento": 0.0,
        "max_destinatarios": 100,
    }
    datos.update(cambios)
    return correo.ConfigCorreo(**datos)


def test_sin_configuracion_devuelve_503(monkeypatch):
    monkeypatch.setattr(correo, "configuracion_correo", lambda: None)
    with pytest.raises(ErrorApi) as exc:
        correo.enviar("cliente@example.com", "Asunto", texto="Hola")
    assert exc.value.status_code == 503
    assert exc.value.codigo == "EMAIL_NO_CONFIGURADO"


def test_configuracion_desde_entorno(monkeypatch):
    for nombre in (
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_SECURITY",
        "SMTP_FROM_EMAIL",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "SMTP_FROM_NAME",
        "SMTP_REPLY_TO",
        "SMTP_VERIFY_CERTS",
        "SMTP_REINTENTOS",
        "SMTP_ESPERA_REINTENTO",
        "SMTP_MAX_DESTINATARIOS",
        "SMTP_TIMEOUT",
    ):
        monkeypatch.delenv(nombre, raising=False)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "no-reply@example.com")
    monkeypatch.setenv("SMTP_SECURITY", "ssl")
    monkeypatch.setenv("SMTP_VERIFY_CERTS", "0")
    monkeypatch.setenv("SMTP_REINTENTOS", "3")
    monkeypatch.setenv("SMTP_FROM_NAME", "Terralia Pruebas")

    config = correo.configuracion_correo()

    assert config is not None
    assert config.host == "smtp.example.com"
    assert config.puerto == 465
    assert config.seguridad == "ssl"
    assert config.verificar_certificados is False
    assert config.reintentos == 3
    assert config.nombre_remitente == "Terralia Pruebas"


def test_envia_texto_html_adjunto_y_copias(smtp_falso, tmp_path):
    adjunto = tmp_path / "informe.txt"
    adjunto.write_text("contenido del informe", encoding="utf-8")

    resultado = correo.enviar(
        ["cliente@example.com", "otro@example.com"],
        "Presupuesto disponible",
        texto="Adjuntamos el presupuesto.",
        html="<p>Adjuntamos el <strong>presupuesto</strong>.</p>",
        cc="copia@example.com",
        bcc="oculto@example.com",
        reply_to="respuestas@example.com",
        adjuntos=[adjunto],
        config=_config(),
    )

    assert resultado.intentos == 1
    assert resultado.destinatarios == (
        "cliente@example.com",
        "otro@example.com",
        "copia@example.com",
        "oculto@example.com",
    )
    servidor = smtp_falso.instancias[0]
    assert servidor.starttls_llamado is True
    assert servidor.ehlo_llamadas == 2
    assert servidor.login_llamado is None
    assert servidor.remitente == "no-reply@terralia.test"
    assert "oculto@example.com" in servidor.destinos

    mensaje = servidor.mensaje
    assert mensaje["Subject"] == "Presupuesto disponible"
    assert mensaje["To"] == "cliente@example.com, otro@example.com"
    assert mensaje["Cc"] == "copia@example.com"
    assert mensaje["Bcc"] is None
    assert mensaje["Reply-To"] == "respuestas@example.com"
    assert "presupuesto" in mensaje.get_body(preferencelist=("plain",)).get_content()
    assert "presupuesto" in mensaje.get_body(preferencelist=("html",)).get_content()

    adjuntos = list(mensaje.iter_attachments())
    assert len(adjuntos) == 1
    assert adjuntos[0].get_filename() == "informe.txt"
    assert adjuntos[0].get_content().strip() == "contenido del informe"


def test_html_sin_texto_genera_version_plana(smtp_falso):
    correo.enviar(
        "cliente@example.com",
        "Asunto",
        html="<p>Hola <strong>mundo</strong></p><script>alert(1)</script>",
        config=_config(),
    )
    texto = smtp_falso.instancias[0].mensaje.get_body(preferencelist=("plain",)).get_content()
    assert "Hola mundo" in texto
    assert "alert" not in texto


def test_asunto_y_cabeceras_no_admiten_inyeccion(smtp_falso):
    resultado = correo.enviar(
        "cliente@example.com",
        "Hola\r\nBcc: intruso@example.com",
        texto="Cuerpo",
        config=_config(),
    )
    assert "\r" not in resultado.asunto
    assert "\n" not in resultado.asunto
    assert smtp_falso.instancias[0].mensaje["Bcc"] is None

    with pytest.raises(ErrorApi) as exc:
        correo.enviar(
            "cliente@example.com",
            "Asunto",
            texto="Cuerpo",
            cabeceras={"From": "otro@example.com"},
            config=_config(),
        )
    assert exc.value.codigo == "EMAIL_INVALIDO"


def test_rechaza_destinatario_invalido(smtp_falso):
    with pytest.raises(ErrorApi) as exc:
        correo.enviar("no-es-un-email", "Asunto", texto="Hola", config=_config())
    assert exc.value.status_code == 422
    assert exc.value.codigo == "EMAIL_INVALIDO"


def test_ssl_y_autenticacion(smtp_falso):
    correo.enviar(
        "cliente@example.com",
        "Asunto",
        texto="Hola",
        config=_config(seguridad="ssl", usuario="usuario", password="clave"),
    )
    servidor = smtp_falso.instancias[0]
    assert servidor.puerto == 587
    assert servidor.starttls_llamado is False
    assert servidor.login_llamado == ("usuario", "clave")


def test_reintenta_fallos_transitorios(smtp_falso, monkeypatch):
    smtp_falso.fallar = 1
    monkeypatch.setattr(correo.time, "sleep", lambda _segundos: None)

    resultado = correo.enviar(
        "cliente@example.com",
        "Asunto",
        texto="Hola",
        config=_config(reintentos=2),
    )

    assert resultado.intentos == 2
    assert len(smtp_falso.instancias) == 2
    assert smtp_falso.instancias[-1].mensaje is not None


def test_fallo_permanente_no_reintenta(smtp_falso, monkeypatch):
    class SMTPAuthFalso(smtp_falso):
        def login(self, usuario, password):
            raise smtplib.SMTPAuthenticationError(535, b"credenciales")

    monkeypatch.setattr(correo.smtplib, "SMTP", SMTPAuthFalso)

    with pytest.raises(ErrorApi) as exc:
        correo.enviar(
            "cliente@example.com",
            "Asunto",
            texto="Hola",
            config=_config(usuario="usuario", password="mala", reintentos=3),
        )
    assert exc.value.codigo == "EMAIL_AUTENTICACION"
    assert len(SMTPAuthFalso.instancias) == 1


def test_envio_con_plantilla(smtp_falso):
    resultado = correo.enviar_plantilla(
        "prueba.html",
        {"nombre": "Ana", "mensaje": "Todo listo."},
        destinatarios="cliente@example.com",
        asunto="Prueba de plantilla",
        config=_config(),
    )
    assert resultado.asunto == "Prueba de plantilla"
    html = smtp_falso.instancias[0].mensaje.get_body(preferencelist=("html",)).get_content()
    assert "Ana" in html
    assert "Todo listo." in html


def test_plantilla_inexistente(smtp_falso):
    with pytest.raises(ErrorApi) as exc:
        correo.enviar_plantilla(
            "no-existe.html",
            {},
            destinatarios="cliente@example.com",
            asunto="Asunto",
            config=_config(),
        )
    assert exc.value.codigo == "EMAIL_PLANTILLA_NO_EXISTE"


def test_envio_async(smtp_falso):
    resultado = asyncio.run(
        correo.enviar_async(
            "cliente@example.com",
            "Asunto asíncrono",
            texto="Hola",
            config=_config(),
        )
    )
    assert resultado.asunto == "Asunto asíncrono"
    assert smtp_falso.instancias[0].mensaje["Subject"] == "Asunto asíncrono"


def test_estado_no_expone_credenciales(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM_EMAIL", "no-reply@example.com")
    monkeypatch.setenv("SMTP_USER", "usuario-secreto")
    monkeypatch.setenv("SMTP_PASSWORD", "clave-secreta")
    estado = correo.estado()
    serializado = str(estado)
    assert estado["configurado"] is True
    assert "usuario-secreto" not in serializado
    assert "clave-secreta" not in serializado
