"""Saneado de evidencias, resultados y payloads de UrbaLex (EX-19).

El sidecar es una fuente externa: lo que llega se recorta y se filtra contra
una lista blanca antes de devolverlo al navegador o de guardarlo. Nunca se
copian campos internos (URLs del túnel, claves, ``internal``…), la respuesta
cruda del sidecar ni texto sin acotar. Las URLs de fuente solo se aceptan con
``https://``, como en el sistema anterior.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.core.errores import ErrorApi

RE_NORMA = re.compile(r"^BOE-A-\d{4}-\d{1,8}$")
RE_ARTICULO = re.compile(r"^[\wáéíóúÁÉÍÓÚñÑ.\-]{1,24}$")
RE_CERTIFICADO = re.compile(r"^[0-9a-f]{16,128}$")
RE_IFC_GUID = re.compile(r"^[A-Za-z0-9_$=+\-]{1,64}$")

MAX_FUENTES = 10
MAX_EXTRACTO = 3500
MAX_TITULO = 160
MAX_LOCALIZADOR = 80
MAX_AFECTACIONES = 10
MAX_AFECTACION = 400
MAX_AVISOS = 10
MAX_AVISO = 300
MAX_RESPUESTA_SIDECAR = 4000
MAX_PAYLOAD_BYTES = 64 * 1024

CAMPOS_VERIFICACION = (
    "estado",
    "ref",
    "id",
    "fuente",
    "verification",
    "checked_at",
)
CAMPOS_METADATA = (
    "titulo",
    "title",
    "fecha_actualizacion",
    "identificador",
    "estado",
    "rango",
)


def texto(valor: Any, maximo: int) -> str | None:
    if valor is None or isinstance(valor, (dict, list)):
        return None
    recortado = str(valor).strip()
    if not recortado:
        return None
    return recortado[:maximo]


def url_https(valor: Any) -> str | None:
    recortado = texto(valor, 500)
    if recortado is None or not recortado.startswith("https://"):
        return None
    return recortado


def booleano(valor: Any) -> bool | None:
    return valor if isinstance(valor, bool) else None


def numero_01(valor: Any) -> float | None:
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
        if 0.0 <= numero <= 1.0:
            return numero
    return None


def _lista_textos(valor: Any, maximo: int, maximo_elemento: int) -> list[str]:
    if not isinstance(valor, list):
        return []
    salida: list[str] = []
    for elemento in valor[:maximo]:
        if isinstance(elemento, dict):
            partes = [
                texto(elemento.get(clave), maximo_elemento // 4)
                for clave in ("descripcion", "texto", "norma", "articulo")
            ]
            elemento = " · ".join(parte for parte in partes if parte)
        recortado = texto(elemento, maximo_elemento)
        if recortado:
            salida.append(recortado)
    return salida


def sanear_verificacion_corta(valor: Any) -> dict[str, Any] | None:
    if not isinstance(valor, dict):
        return None
    limpia = {
        clave: texto(valor.get(clave), 120)
        for clave in CAMPOS_VERIFICACION
        if valor.get(clave) is not None
    }
    return limpia or None


def sanear_fuente(datos: Any) -> dict[str, Any] | None:
    """Fuente normalizada: id, título, localizador, extracto y URL https.

    Acepta tanto los nombres del sidecar (``evidence_id``/``excerpt``…) como los
    del payload ya guardado (``id``/``extracto``…).
    """
    if not isinstance(datos, dict):
        return None
    identificador = texto(
        datos.get("evidence_id") or datos.get("id"), 80
    )
    extracto = texto(
        datos.get("excerpt")
        or datos.get("quote")
        or datos.get("text")
        or datos.get("extracto"),
        MAX_EXTRACTO,
    )
    if identificador is None or extracto is None:
        return None
    fuente = {
        "id": identificador,
        "titulo": texto(
            datos.get("title")
            or datos.get("document")
            or datos.get("source")
            or datos.get("titulo"),
            MAX_TITULO,
        ),
        "localizador": texto(
            datos.get("locator")
            or datos.get("reference")
            or datos.get("localizador"),
            MAX_LOCALIZADOR,
        ),
        "extracto": extracto,
        "url": url_https(datos.get("source_url") or datos.get("url")),
        "norm_id": (
            texto(datos.get("norm_id"), 40)
            if RE_NORMA.match(str(datos.get("norm_id") or ""))
            else None
        ),
        "article": (
            texto(datos.get("article"), 24)
            if RE_ARTICULO.match(str(datos.get("article") or ""))
            else None
        ),
    }
    return {clave: valor for clave, valor in fuente.items() if valor is not None}


def sanear_fuente_publica(datos: Any) -> dict[str, Any] | None:
    """Fuente con los nombres del contrato (``evidence_id``, ``excerpt``…)."""
    fuente = sanear_fuente(datos)
    if fuente is None:
        return None
    publica = {
        "evidence_id": fuente["id"],
        "title": fuente.get("titulo"),
        "document": fuente.get("titulo"),
        "locator": fuente.get("localizador"),
        "excerpt": fuente["extracto"],
        "source_url": fuente.get("url"),
        "norm_id": fuente.get("norm_id"),
        "article": fuente.get("article"),
    }
    return {clave: valor for clave, valor in publica.items() if valor is not None}



def sanear_evidencias(datos: Any, maximo: int = 10) -> list[dict[str, Any]]:
    if not isinstance(datos, list):
        return []
    salida: list[dict[str, Any]] = []
    for elemento in datos[:maximo]:
        fuente = sanear_fuente(elemento)
        if fuente is not None:
            salida.append(fuente)
    return salida


def abstencion(datos: dict[str, Any], evidencias: list[dict[str, Any]]) -> bool:
    return (
        datos.get("status") == "abstained"
        or datos.get("result_type") == "abstained"
        or not evidencias
    )


def sanear_resultado(datos: Any) -> dict[str, Any]:
    """Resultado extractivo saneado de ``chat_decide``/``consulta``."""
    if not isinstance(datos, dict):
        raise ErrorApi(502, "URBALEX_ERROR", "El sidecar devolvió JSON ilegible.")
    evidencias = [
        fuente
        for fuente in (
            sanear_fuente_publica(elemento)
            for elemento in (
                datos.get("primary_evidence")
                if isinstance(datos.get("primary_evidence"), list)
                else []
            )[:MAX_FUENTES]
        )
        if fuente is not None
    ]
    return {
        "status": texto(datos.get("status"), 40),
        "result_type": texto(datos.get("result_type"), 40),
        "confidence": numero_01(datos.get("confidence")),
        "answer": texto(datos.get("answer"), MAX_RESPUESTA_SIDECAR),
        "reason": texto(datos.get("reason"), 500),
        "warnings": _lista_textos(datos.get("warnings"), MAX_AVISOS, MAX_AVISO),
        "guardrails": _lista_textos(
            datos.get("guardrails"), MAX_AVISOS, MAX_AVISO
        ),
        "verification": sanear_verificacion_corta(datos.get("verification")),
        "primary_evidence": evidencias,
        "abstencion": abstencion(datos, evidencias),
    }


def sanear_vigencia(datos: Any) -> dict[str, Any]:
    if not isinstance(datos, dict):
        raise ErrorApi(502, "URBALEX_ERROR", "El sidecar devolvió JSON ilegible.")
    verification = texto(datos.get("verification"), 80)
    estado = texto(datos.get("status_") or datos.get("status"), 40)
    marcas = " ".join(
        parte
        for parte in (
            verification or "",
            estado or "",
            str(datos.get("derogada") or ""),
        )
    ).lower()
    derogada = bool(datos.get("derogada") is True or "derogad" in marcas)
    avisos = _lista_textos(datos.get("warnings"), MAX_AVISOS, MAX_AVISO)
    if derogada and not any("DEROGADA" in aviso.upper() for aviso in avisos):
        avisos.append("El BOE publica esta disposición como DEROGADA.")
    metadatos_origen = datos.get("metadata") if isinstance(datos.get("metadata"), dict) else {}
    metadatos = {
        clave: texto(metadatos_origen.get(clave), 160)
        for clave in CAMPOS_METADATA
        if metadatos_origen.get(clave) is not None
    }
    afectaciones = _lista_textos(
        datos.get("affectations") or datos.get("afectaciones"),
        MAX_AFECTACIONES,
        MAX_AFECTACION,
    )
    return {
        "ok": True,
        "title": texto(
            datos.get("title") or metadatos_origen.get("titulo")
            or metadatos_origen.get("title"),
            300,
        ),
        "verification": verification,
        "status_": estado,
        "derogada": derogada,
        "checked_at": texto(datos.get("checked_at"), 40),
        "metadata": metadatos,
        "affectations": afectaciones,
        "article_text": texto(datos.get("article_text"), MAX_RESPUESTA_SIDECAR),
        "warnings": avisos,
    }


def sanear_certificado(datos: Any) -> dict[str, Any]:
    if not isinstance(datos, dict):
        raise ErrorApi(502, "URBALEX_ERROR", "El sidecar devolvió JSON ilegible.")
    identificador = texto(datos.get("certificate_id") or datos.get("id"), 128)
    if identificador is None or not RE_CERTIFICADO.match(identificador):
        raise ErrorApi(
            502, "URBALEX_ERROR", "El sidecar devolvió un certificado sin id válido."
        )
    return {
        "ok": True,
        "certificate_id": identificador,
        "status": texto(datos.get("status"), 40),
        "verification": texto(datos.get("verification"), 80),
        "checked_at": texto(datos.get("checked_at"), 40),
        "warnings": _lista_textos(datos.get("warnings"), MAX_AVISOS, MAX_AVISO),
    }


def sanear_certificado_json(datos: Any) -> dict[str, Any]:
    """JSON de certificado con lista blanca (sin campos internos del sidecar)."""
    if not isinstance(datos, dict):
        raise ErrorApi(502, "URBALEX_ERROR", "El certificado no es un objeto JSON.")
    salida: dict[str, Any] = {}
    for clave in (
        "certificate_id",
        "id",
        "norm_id",
        "article",
        "status",
        "verification",
        "checked_at",
        "issued_at",
        "title",
        "titulo",
    ):
        valor = texto(datos.get(clave), 300)
        if valor is not None:
            salida[clave] = valor
    hashes = datos.get("hashes")
    if isinstance(hashes, dict):
        salida["hashes"] = {
            texto(clave, 40): texto(valor, 200)
            for clave, valor in hashes.items()
            if texto(clave, 40) and texto(valor, 200)
        }
    salida["warnings"] = _lista_textos(
        datos.get("warnings"), MAX_AVISOS, MAX_AVISO
    )
    return salida


def sanear_payload(datos: Any) -> dict[str, Any]:
    """Lista blanca del ``payload`` de una evidencia, acotada a 64 KB."""
    if not isinstance(datos, dict):
        return {}
    salida: dict[str, Any] = {}
    for clave in ("pregunta_original", "pregunta_usada", "q", "pregunta"):
        valor = texto(datos.get(clave), 1200)
        if valor is not None:
            salida[clave] = valor
    for clave in ("abstencion", "derogada", "normalizada"):
        valor = booleano(datos.get(clave))
        if valor is not None:
            salida[clave] = valor
    for clave in ("result_type", "status"):
        valor = texto(datos.get(clave), 40)
        if valor is not None:
            salida[clave] = valor
    if "confidence" in datos:
        confianza = numero_01(datos.get("confidence"))
        if confianza is not None:
            salida["confidence"] = confianza
    for clave in ("verification", "checked_at"):
        valor = texto(datos.get(clave), 80 if clave == "verification" else 40)
        if valor is not None:
            salida[clave] = valor
    if "afectaciones" in datos:
        salida["afectaciones"] = _lista_textos(
            datos.get("afectaciones"), MAX_AFECTACIONES, MAX_AFECTACION
        )
    if "avisos" in datos:
        salida["avisos"] = _lista_textos(
            datos.get("avisos"), MAX_AVISOS, MAX_AVISO
        )
    if "fuentes" in datos:
        salida["fuentes"] = sanear_evidencias(datos.get("fuentes"), MAX_FUENTES)

    return _recortar_payload(salida)


def _recortar_payload(payload: dict[str, Any]) -> dict[str, Any]:
    def tamano(valor: dict[str, Any]) -> int:
        return len(
            json.dumps(valor, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
        )

    if tamano(payload) <= MAX_PAYLOAD_BYTES:
        return payload
    copia = dict(payload)
    for clave in ("fuentes", "afectaciones", "avisos"):
        lista = copia.get(clave)
        while isinstance(lista, list) and lista and tamano(copia) > MAX_PAYLOAD_BYTES:
            lista.pop()
    if tamano(copia) > MAX_PAYLOAD_BYTES:
        for clave in ("pregunta_original", "pregunta_usada", "q", "pregunta"):
            if isinstance(copia.get(clave), str):
                copia[clave] = copia[clave][:200]
    if tamano(copia) > MAX_PAYLOAD_BYTES:
        return {}
    return copia
