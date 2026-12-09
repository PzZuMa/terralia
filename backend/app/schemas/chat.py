"""Esquemas del asistente chat (EX-16).

El cuerpo es cerrado: solo ``mensajes`` y un ``proyectoId`` opcional. El
``contexto`` del proyecto lo construye el servidor (nunca se acepta libre del
cliente) y el rol del mensaje se sanea después: un ``system``/``developer``/
``tool`` se descarta sin rechazar la petición, pero un campo desconocido en el
sobre o en un mensaje responde 422 ``CHAT_INVALIDO``.

Los límites de esquema son deliberadamente amplios (100 mensajes); el recorte
efectivo a 12 mensajes y 8.000 caracteres por contenido lo aplica el servicio
para que el comportamiento sea el mismo que el del sistema anterior.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class MensajeChat(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str
    content: str


class ChatEntrada(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mensajes: list[MensajeChat] = Field(max_length=100)
    proyectoId: str | None = None


class RespuestaChat(BaseModel):
    ok: bool = True
    respuesta: str
    modelo: str
