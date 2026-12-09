#!/usr/bin/env python3
"""Servidor MCP stdio de Terralia (EX-22).

Un cliente MCP (p. ej. un bot de x.ai/Grok) lanza este proceso como hijo y
habla JSON-RPC 2.0 por ``stdin``/``stdout``, una línea por mensaje. No abre
ningún puerto ni servicio: es un proceso local de vida ligada a su cliente.

Configuración exclusivamente por entorno:

* ``TERRALIA_URL``: base de la API (solo ``http``/``https``, sin credenciales
  embebidas, query ni fragmento).
* ``TERRALIA_TOKEN``: token de agente ``obra_ag_…``. Nunca se pasa por
  argumentos, no se lee de ficheros y no se escribe en stdout, stderr ni en
  los resultados.

Cada herramienta llama a la API de agente con ``Authorization: Bearer`` y
devuelve el resultado tal cual o una proyección de solo lectura. El servidor
no reimplementa la lógica de negocio: la API sigue aplicando ámbitos, rol
efectivo, RLS, cuotas y la traza ``agentes_uso``. No accede a la base de datos
ni a ficheros locales.

Transporte: JSON-RPC 2.0 por líneas (el framing stdio del protocolo MCP). Se
implementa con la biblioteca estándar para no añadir dependencias ni servicios
al despliegue; ``httpx2`` ya está en ``requirements.txt``.

Las doce herramientas conservan el nombre y el orden del sistema anterior. Dos
quedan como exclusión documentada porque el contrato de agente EX-21 no expone
el dato: ``terralia_aprendizajes`` (métricas de aprendizaje de la organización)
y ``terralia_comparar_presupuesto_modelo`` (partidas del presupuesto). Se
mantienen en ``tools/list`` para no romper a los clientes y responden
``HERRAMIENTA_NO_DISPONIBLE`` sin llamar a la API.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, urlparse

import httpx2 as httpx

NOMBRE = "terralia"
VERSION = "1.0.0"
PROTOCOLO = "2024-11-05"

PREFIJO_TOKEN = "obra_ag_"
MAX_TOKEN = 200
MAX_RESPUESTA_BYTES = 2 * 1024 * 1024
MAX_DETALLE = 500

TIMEOUT_CONEXION = 10.0
TIMEOUT_LECTURA = 120.0
TIMEOUT_ESCRITURA = 30.0

PARAMETROS_FREECAD: dict[str, tuple[float, float]] = {
    "grosorMuro": (0.02, 2.0),
    "alturaMuro": (0.1, 30.0),
    "cantoLosa": (0.02, 2.0),
}


class ErrorMcp(Exception):
    """Error estable que se devuelve como ``isError`` de la herramienta."""

    def __init__(self, codigo: str, detalle: str | None = None) -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.detalle = detalle


# ---------------------------------------------------------------------------
# Esquemas de las herramientas
# ---------------------------------------------------------------------------


def _esquema(
    propiedades: dict[str, Any] | None = None,
    requeridos: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": propiedades or {},
        "required": requeridos or [],
        "additionalProperties": False,
    }


def _texto_esquema(
    descripcion: str,
    *,
    minimo: int = 1,
    maximo: int = 80,
) -> dict[str, Any]:
    return {
        "type": "string",
        "minLength": minimo,
        "maxLength": maximo,
        "description": descripcion,
    }


HERRAMIENTAS: list[dict[str, Any]] = [
    {
        "name": "terralia_skills",
        "description": (
            "Lista las skills del copiloto disponibles para ESTE agente, "
            "agrupadas por vista. Indica si una skill necesita registro de "
            "foco (ref) o texto de entrada."
        ),
        "inputSchema": _esquema(),
    },
    {
        "name": "terralia_ejecutar_skill",
        "description": (
            "Ejecuta una skill del copiloto de Terralia con los datos reales "
            "del estudio. Si la skill produce propuestas, NO se aplican: "
            "quedan en la bandeja del estudio para que una persona decida."
        ),
        "inputSchema": _esquema(
            {
                "vista": _texto_esquema(
                    "Vista/pestaña de la skill (p. ej. Tareas, Expedientes).",
                    maximo=80,
                ),
                "skill": _texto_esquema(
                    "Id de la skill (ver terralia_skills).", maximo=120
                ),
                "entrada": _texto_esquema(
                    "Texto de entrada si la skill lo pide.",
                    minimo=0,
                    maximo=6000,
                ),
                "refId": _texto_esquema(
                    "Id del registro de foco si la skill lo exige.",
                    maximo=80,
                ),
            },
            ["vista", "skill"],
        ),
    },
    {
        "name": "terralia_boletin",
        "description": (
            "Último boletín de la organización virtual del estudio (qué "
            "hicieron los departamentos-agente en el último ciclo)."
        ),
        "inputSchema": _esquema(),
    },
    {
        "name": "terralia_bandeja",
        "description": (
            "Número de propuestas pendientes de aprobación humana en la "
            "bandeja de la organización."
        ),
        "inputSchema": _esquema(),
    },
    {
        "name": "terralia_aprendizajes",
        "description": (
            "NO DISPONIBLE en el contrato de agente actual: la organización "
            "no expone al agente las métricas de aprendizaje ni su evidencia. "
            "La llamada responde un error explicativo sin consultar la API."
        ),
        "inputSchema": _esquema(),
    },
    {
        "name": "terralia_cad_estado",
        "description": (
            "Estado CAD/BIM del estudio: motor DXF, FreeCAD disponible y "
            "últimos modelos 3D generados (solo lectura)."
        ),
        "inputSchema": _esquema(),
    },
    {
        "name": "terralia_normativa",
        "description": (
            "Consulta el módulo normativo (Terral/UrbaLex) con citas "
            "verificadas. El expedienteId se valida contra el asiento del "
            "agente; la consulta no persiste evidencias desde esta "
            "herramienta."
        ),
        "inputSchema": _esquema(
            {
                "consulta": _texto_esquema(
                    "La duda normativa en lenguaje natural (5–2000 caracteres).",
                    minimo=5,
                    maximo=2000,
                ),
                "expedienteId": _texto_esquema(
                    "Id del expediente a validar (opcional).", maximo=80
                ),
            },
            ["consulta"],
        ),
    },
    {
        "name": "terralia_proyectos",
        "description": (
            "Lista las obras con mesa del estudio: id, nombre, partidas, "
            "escala y si tienen plano. Úsalo para elegir el proyectoId de las "
            "skills de mesa o de FreeCAD."
        ),
        "inputSchema": _esquema(),
    },
    {
        "name": "terralia_skill_mesa",
        "description": (
            "Ejecuta una skill del copiloto de la MESA de obra sobre un "
            "proyecto concreto. Los hechos salen del proyecto leído en el "
            "servidor. Los capítulos de mesa no se encolan en la bandeja "
            "(exclusión del contrato de agente)."
        ),
        "inputSchema": _esquema(
            {
                "proyectoId": _texto_esquema(
                    "Id del proyecto (ver terralia_proyectos).", maximo=80
                ),
                "vista": _texto_esquema(
                    "Vista de la mesa (Mesa:Med, Mesa:Escala, …).", maximo=80
                ),
                "skill": _texto_esquema(
                    "Id de la skill de mesa (p. ej. revisar-partidas).",
                    maximo=120,
                ),
                "entrada": _texto_esquema(
                    "Texto de entrada si la skill lo pide.",
                    minimo=0,
                    maximo=6000,
                ),
            },
            ["proyectoId", "vista", "skill"],
        ),
    },
    {
        "name": "terralia_freecad_modelo",
        "description": (
            "Genera un modelo 3D FreeCAD desde las mediciones de un proyecto "
            "del estudio. Devuelve el informe con volúmenes y áreas. Cuota: 3 "
            "modelos por hora. El modelo es un artefacto nuevo: no modifica "
            "datos del proyecto."
        ),
        "inputSchema": _esquema(
            {
                "proyectoId": _texto_esquema(
                    "Id del proyecto (ver terralia_proyectos).", maximo=80
                ),
                "parametros": {
                    "type": "object",
                    "description": "Parámetros del modelo (opcionales).",
                    "properties": {
                        "grosorMuro": {
                            "type": "number",
                            "minimum": 0.02,
                            "maximum": 2,
                            "description": "Grosor de muro en metros.",
                        },
                        "alturaMuro": {
                            "type": "number",
                            "minimum": 0.1,
                            "maximum": 30,
                            "description": "Altura de muro en metros.",
                        },
                        "cantoLosa": {
                            "type": "number",
                            "minimum": 0.02,
                            "maximum": 2,
                            "description": "Canto de losa en metros.",
                        },
                    },
                    "additionalProperties": False,
                },
            },
            ["proyectoId"],
        ),
    },
    {
        "name": "terralia_freecad_informe",
        "description": (
            "Lee el informe de un modelo FreeCAD generado previamente "
            "(volúmenes, áreas y parámetros). Solo si el modelo es del asiento "
            "del agente."
        ),
        "inputSchema": _esquema(
            {
                "id": _texto_esquema(
                    "Id del modelo (UUID; lo devuelve terralia_freecad_modelo).",
                    maximo=80,
                )
            },
            ["id"],
        ),
    },
    {
        "name": "terralia_comparar_presupuesto_modelo",
        "description": (
            "NO DISPONIBLE en el contrato de agente actual: no expone las "
            "partidas del presupuesto del estudio. La comparación fina se "
            "hace en la pestaña CAD de Terralia; la llamada responde un error "
            "explicativo sin consultar la API."
        ),
        "inputSchema": _esquema(
            {
                "id": _texto_esquema(
                    "Id del modelo FreeCAD a comparar.", maximo=80
                )
            },
            ["id"],
        ),
    },
]

EXCLUIDAS: dict[str, str] = {
    "terralia_aprendizajes": (
        "El contrato de agente EX-21 no expone las métricas de aprendizaje "
        "de la organización al agente."
    ),
    "terralia_comparar_presupuesto_modelo": (
        "El contrato de agente EX-21 no expone las partidas del presupuesto "
        "del estudio. La comparación fina se hace en la pestaña CAD de "
        "Terralia."
    ),
}


# ---------------------------------------------------------------------------
# Validación de argumentos
# ---------------------------------------------------------------------------


def _objeto(args: Any) -> dict[str, Any]:
    if args is None:
        return {}
    if not isinstance(args, dict):
        raise ErrorMcp("ARGUMENTOS_INVALIDOS", "Los argumentos deben ser un objeto.")
    return args


def _cerrado(args: Any, permitidos: set[str]) -> dict[str, Any]:
    objeto = _objeto(args)
    sobran = sorted(set(objeto) - permitidos)
    if sobran:
        raise ErrorMcp(
            "ARGUMENTOS_INVALIDOS", f"Argumento no permitido: {sobran[0]}"
        )
    return objeto


def _texto(
    args: dict[str, Any],
    clave: str,
    *,
    requerido: bool = False,
    minimo: int = 0,
    maximo: int = 2000,
) -> str | None:
    valor = args.get(clave)
    if valor is None:
        if requerido:
            raise ErrorMcp("ARGUMENTOS_INVALIDOS", f"Falta {clave}.")
        return None
    if not isinstance(valor, str):
        raise ErrorMcp("ARGUMENTOS_INVALIDOS", f"{clave} debe ser texto.")
    if len(valor) < minimo:
        raise ErrorMcp(
            "ARGUMENTOS_INVALIDOS",
            f"{clave} debe tener al menos {minimo} caracteres.",
        )
    if len(valor) > maximo:
        raise ErrorMcp(
            "ARGUMENTOS_INVALIDOS", f"{clave} supera {maximo} caracteres."
        )
    return valor


def _uuid_texto(args: dict[str, Any], clave: str) -> str:
    valor = _texto(args, clave, requerido=True, minimo=1, maximo=80)
    assert valor is not None
    try:
        return str(uuid.UUID(valor))
    except (TypeError, ValueError):
        raise ErrorMcp("ARGUMENTOS_INVALIDOS", f"{clave} debe ser un UUID.") from None


def _parametros_freecad(args: dict[str, Any]) -> dict[str, float] | None:
    valor = args.get("parametros")
    if valor is None:
        return None
    if not isinstance(valor, dict):
        raise ErrorMcp("ARGUMENTOS_INVALIDOS", "parametros debe ser un objeto.")
    sobran = sorted(set(valor) - set(PARAMETROS_FREECAD))
    if sobran:
        raise ErrorMcp(
            "ARGUMENTOS_INVALIDOS", f"Parámetro no permitido: {sobran[0]}"
        )
    salida: dict[str, float] = {}
    for clave, (minimo, maximo) in PARAMETROS_FREECAD.items():
        if clave not in valor:
            continue
        numero = valor[clave]
        if isinstance(numero, bool) or not isinstance(numero, (int, float)):
            raise ErrorMcp(
                "ARGUMENTOS_INVALIDOS", f"{clave} debe ser un número."
            )
        decimal = float(numero)
        if not minimo <= decimal <= maximo:
            raise ErrorMcp(
                "ARGUMENTOS_INVALIDOS",
                f"{clave} debe estar entre {minimo} y {maximo}.",
            )
        salida[clave] = decimal
    return salida


# ---------------------------------------------------------------------------
# Configuración y transporte HTTP
# ---------------------------------------------------------------------------


def _configuracion() -> tuple[str, str]:
    token = (os.environ.get("TERRALIA_TOKEN") or "").strip()
    if not token:
        raise ErrorMcp("TOKEN_FALTA", "Falta TERRALIA_TOKEN en el entorno.")
    if not token.startswith(PREFIJO_TOKEN) or len(token) > MAX_TOKEN:
        raise ErrorMcp(
            "TOKEN_INVALIDO",
            "TERRALIA_TOKEN no es un token de agente obra_ag_…",
        )

    base = (os.environ.get("TERRALIA_URL") or "").strip().rstrip("/")
    if not base:
        raise ErrorMcp(
            "CONFIGURACION_INVALIDA", "Falta TERRALIA_URL en el entorno."
        )
    if any(caracter.isspace() for caracter in base):
        raise ErrorMcp(
            "CONFIGURACION_INVALIDA", "TERRALIA_URL no puede contener espacios."
        )
    try:
        partes = urlparse(base)
    except ValueError:
        raise ErrorMcp(
            "CONFIGURACION_INVALIDA", "TERRALIA_URL no es una URL válida."
        ) from None
    if (
        partes.scheme not in {"http", "https"}
        or not partes.netloc
        or partes.username
        or partes.password
        or partes.query
        or partes.fragment
    ):
        raise ErrorMcp(
            "CONFIGURACION_INVALIDA",
            "TERRALIA_URL debe ser http(s), sin credenciales, query ni fragmento.",
        )
    return base, token


def _cliente() -> httpx.Client:
    return httpx.Client(
        timeout=httpx.Timeout(
            connect=TIMEOUT_CONEXION,
            read=TIMEOUT_LECTURA,
            write=TIMEOUT_ESCRITURA,
            pool=TIMEOUT_CONEXION,
        ),
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": f"{NOMBRE}-mcp/{VERSION}"},
        limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
    )


def _leer_respuesta(respuesta: httpx.Response) -> bytes:
    trozos: list[bytes] = []
    total = 0
    for trozo in respuesta.iter_bytes():
        total += len(trozo)
        if total > MAX_RESPUESTA_BYTES:
            raise ErrorMcp(
                "RESPUESTA_DEMASIADO_GRANDE",
                "La respuesta de la API supera el límite permitido.",
            )
        trozos.append(trozo)
    return b"".join(trozos)


def _json_o_none(crudo: bytes) -> Any:
    if not crudo:
        return None
    try:
        return json.loads(crudo.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None


def _codigo_error(estado: int, datos: Any) -> str:
    if isinstance(datos, dict):
        codigo = datos.get("error")
        if (
            isinstance(codigo, str)
            and 0 < len(codigo) <= 80
            and all(
                caracter.isupper()
                or caracter.isdigit()
                or caracter == "_"
                for caracter in codigo
            )
        ):
            return codigo
    if estado == 401:
        return "TOKEN_INVALIDO"
    if estado == 403:
        return "FUERA_DE_AMBITO"
    if estado == 429:
        return "CUOTA_AGENTE"
    if estado == 501:
        return "FREECAD_NO_DISPONIBLE"
    return f"HTTP_{estado}"


def _detalle_error(datos: Any) -> str | None:
    if not isinstance(datos, dict):
        return None
    detalle = datos.get("detalle")
    if isinstance(detalle, str) and detalle.strip():
        return detalle.strip()[:MAX_DETALLE]
    return None


def _peticion(
    metodo: str, ruta: str, cuerpo: dict[str, Any] | None = None
) -> dict[str, Any]:
    base, token = _configuracion()
    url = base + ruta
    cabeceras = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    datos: bytes | None = None
    if cuerpo is not None:
        datos = json.dumps(
            cuerpo, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        cabeceras["Content-Type"] = "application/json"

    try:
        with _cliente() as cliente:
            with cliente.stream(
                metodo, url, headers=cabeceras, content=datos
            ) as respuesta:
                estado = respuesta.status_code
                crudo = _leer_respuesta(respuesta)
    except httpx.TimeoutException:
        raise ErrorMcp(
            "TERRALIA_TIMEOUT", "La API de Terralia no respondió a tiempo."
        ) from None
    except httpx.InvalidURL:
        raise ErrorMcp(
            "CONFIGURACION_INVALIDA", "TERRALIA_URL no es una URL válida."
        ) from None
    except httpx.RequestError:
        raise ErrorMcp(
            "TERRALIA_NO_DISPONIBLE", "No se pudo conectar con la API de Terralia."
        ) from None

    if 300 <= estado < 400:
        raise ErrorMcp(
            "REDIRECCION_RECHAZADA",
            "La API respondió con una redirección y no se sigue.",
        )

    datos_json = _json_o_none(crudo)
    if 200 <= estado < 300:
        if not isinstance(datos_json, dict):
            raise ErrorMcp(
                "RESPUESTA_INVALIDA", "La API no devolvió un objeto JSON."
            )
        return datos_json

    raise ErrorMcp(
        _codigo_error(estado, datos_json), _detalle_error(datos_json)
    )


# ---------------------------------------------------------------------------
# Implementación de las herramientas
# ---------------------------------------------------------------------------


def _resultado_skill(datos: dict[str, Any]) -> dict[str, Any]:
    hechos = datos.get("hechos")
    return {
        "hechos": hechos if isinstance(hechos, list) else [],
        "texto": datos.get("texto"),
        "aviso": datos.get("aviso"),
        "aBandeja": int(datos.get("aBandeja") or 0),
        "detalle": datos.get("detalleBandeja"),
    }


def _skills(args: Any) -> dict[str, Any]:
    _cerrado(args, set())
    datos = _peticion("GET", "/api/agentes/skills")
    catalogo = datos.get("skills")
    if not isinstance(catalogo, dict):
        raise ErrorMcp(
            "RESPUESTA_INVALIDA", "La API no devolvió el catálogo de skills."
        )
    lineas: list[str] = []
    for vista, lista in catalogo.items():
        if not isinstance(lista, list):
            continue
        for skill in lista:
            if not isinstance(skill, dict):
                continue
            linea = (
                f"{vista} · {skill.get('id') or ''} — "
                f"{skill.get('nombre') or ''}: {skill.get('desc') or ''}"
            )
            entrada = skill.get("entrada")
            if isinstance(entrada, dict) and entrada.get("req"):
                linea += " [entrada requerida]"
            if skill.get("refObligatoria"):
                linea += " [registro requerido]"
            lineas.append(linea)
    return {
        "llm": bool(datos.get("llm")),
        "skills": lineas or ["(sin skills en los ámbitos de este agente)"],
    }


def _ejecutar_skill(args: Any) -> dict[str, Any]:
    datos = _cerrado(args, {"vista", "skill", "entrada", "refId"})
    vista = _texto(datos, "vista", requerido=True, minimo=1, maximo=80)
    skill = _texto(datos, "skill", requerido=True, minimo=1, maximo=120)
    entrada = _texto(datos, "entrada", maximo=6000) or ""
    ref_id = _texto(datos, "refId", maximo=80) or None
    respuesta = _peticion(
        "POST",
        "/api/agentes/skill",
        {
            "vista": vista,
            "skill": skill,
            "entrada": entrada,
            "refId": ref_id,
        },
    )
    return _resultado_skill(respuesta)


def _boletin(args: Any) -> dict[str, Any]:
    _cerrado(args, set())
    datos = _peticion("GET", "/api/agentes/organizacion")
    boletin = datos.get("boletin")
    return {
        "ultimoCiclo": datos.get("ultimoCiclo"),
        "boletin": boletin.get("texto") if isinstance(boletin, dict) else None,
        "bandejaPendiente": int(datos.get("bandejaPendiente") or 0),
    }


def _bandeja(args: Any) -> dict[str, Any]:
    _cerrado(args, set())
    datos = _peticion("GET", "/api/agentes/organizacion")
    return {"pendientes": int(datos.get("bandejaPendiente") or 0)}


def _cad_estado(args: Any) -> dict[str, Any]:
    _cerrado(args, set())
    return _peticion("GET", "/api/agentes/cad")


def _normativa(args: Any) -> dict[str, Any]:
    datos = _cerrado(args, {"consulta", "expedienteId"})
    consulta = _texto(
        datos, "consulta", requerido=True, minimo=5, maximo=2000
    )
    expediente = _texto(datos, "expedienteId", maximo=80) or None
    respuesta = _peticion(
        "POST",
        "/api/agentes/normativa",
        {"consulta": consulta, "expedienteId": expediente},
    )
    fuentes = respuesta.get("fuentes")
    return {
        "abstencion": bool(respuesta.get("abstencion")),
        "fuentes": fuentes if isinstance(fuentes, list) else [],
        "respuesta": respuesta.get("respuesta"),
        "aviso": respuesta.get("aviso"),
        "llm": bool(respuesta.get("llm")),
    }


def _proyectos(args: Any) -> dict[str, Any]:
    _cerrado(args, set())
    return _peticion("GET", "/api/agentes/proyectos")


def _skill_mesa(args: Any) -> dict[str, Any]:
    datos = _cerrado(args, {"proyectoId", "vista", "skill", "entrada"})
    proyecto = _texto(
        datos, "proyectoId", requerido=True, minimo=1, maximo=80
    )
    vista = _texto(datos, "vista", requerido=True, minimo=1, maximo=80)
    skill = _texto(datos, "skill", requerido=True, minimo=1, maximo=120)
    entrada = _texto(datos, "entrada", maximo=6000) or ""
    respuesta = _peticion(
        "POST",
        "/api/agentes/skill-mesa",
        {
            "proyectoId": proyecto,
            "vista": vista,
            "skill": skill,
            "entrada": entrada,
        },
    )
    return _resultado_skill(respuesta)


def _freecad_modelo(args: Any) -> dict[str, Any]:
    datos = _cerrado(args, {"proyectoId", "parametros"})
    proyecto = _texto(
        datos, "proyectoId", requerido=True, minimo=1, maximo=80
    )
    parametros = _parametros_freecad(datos)
    cuerpo: dict[str, Any] = {"proyectoId": proyecto}
    if parametros is not None:
        cuerpo["parametros"] = parametros
    respuesta = _peticion("POST", "/api/agentes/freecad", cuerpo)
    return {
        "id": str(respuesta.get("id") or ""),
        "informe": respuesta.get("informe"),
    }


def _freecad_informe(args: Any) -> dict[str, Any]:
    datos = _cerrado(args, {"id"})
    modelo = _uuid_texto(datos, "id")
    respuesta = _peticion(
        "GET", f"/api/agentes/freecad/{quote(modelo, safe='')}"
    )
    return {
        "id": str(respuesta.get("id") or modelo),
        "informe": respuesta.get("informe"),
    }


MANEJADORES: dict[str, Callable[[Any], dict[str, Any]]] = {
    "terralia_skills": _skills,
    "terralia_ejecutar_skill": _ejecutar_skill,
    "terralia_boletin": _boletin,
    "terralia_bandeja": _bandeja,
    "terralia_cad_estado": _cad_estado,
    "terralia_normativa": _normativa,
    "terralia_proyectos": _proyectos,
    "terralia_skill_mesa": _skill_mesa,
    "terralia_freecad_modelo": _freecad_modelo,
    "terralia_freecad_informe": _freecad_informe,
}


def _llamar(nombre: Any, argumentos: Any) -> dict[str, Any]:
    if isinstance(nombre, str) and nombre in EXCLUIDAS:
        raise ErrorMcp("HERRAMIENTA_NO_DISPONIBLE", EXCLUIDAS[nombre])
    if not isinstance(nombre, str) or nombre not in MANEJADORES:
        raise ErrorMcp(
            "HERRAMIENTA_DESCONOCIDA",
            f"Herramienta desconocida: {str(nombre)[:80]}",
        )
    return MANEJADORES[nombre](argumentos)


# ---------------------------------------------------------------------------
# JSON-RPC por stdio
# ---------------------------------------------------------------------------


def _texto_error(error: ErrorMcp) -> str:
    texto = f"ERROR: {error.codigo}"
    if error.detalle:
        texto += f" · {error.detalle}"
    return texto


def _responder(
    salida: Any,
    identificador: Any,
    *,
    resultado: Any = None,
    error: dict[str, Any] | None = None,
) -> None:
    mensaje: dict[str, Any] = {"jsonrpc": "2.0", "id": identificador}
    if error is not None:
        mensaje["error"] = error
    else:
        mensaje["result"] = resultado
    salida.write(
        json.dumps(mensaje, ensure_ascii=False, separators=(",", ":")) + "\n"
    )
    salida.flush()


def _resultado_error(error: ErrorMcp) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": _texto_error(error)}],
        "isError": True,
    }


def _procesar(mensaje: dict[str, Any], salida: Any) -> None:
    tiene_id = "id" in mensaje
    identificador = mensaje.get("id")
    metodo = mensaje.get("method")

    if not isinstance(metodo, str):
        if tiene_id:
            _responder(
                salida,
                identificador,
                error={"code": -32600, "message": "Invalid Request"},
            )
        return

    if metodo == "initialize":
        if tiene_id:
            _responder(
                salida,
                identificador,
                resultado={
                    "protocolVersion": PROTOCOLO,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": NOMBRE, "version": VERSION},
                },
            )
        return

    if metodo in {"notifications/initialized", "notifications/cancelled"}:
        return

    if metodo == "ping":
        if tiene_id:
            _responder(salida, identificador, resultado={})
        return

    if metodo == "tools/list":
        if tiene_id:
            _responder(
                salida, identificador, resultado={"tools": HERRAMIENTAS}
            )
        return

    if metodo == "tools/call":
        params = mensaje.get("params")
        if not isinstance(params, dict):
            if tiene_id:
                _responder(
                    salida,
                    identificador,
                    error={"code": -32602, "message": "Invalid params"},
                )
            return
        try:
            resultado = _llamar(params.get("name"), params.get("arguments"))
        except ErrorMcp as error:
            if tiene_id:
                _responder(
                    salida, identificador, resultado=_resultado_error(error)
                )
            return
        except Exception:
            if tiene_id:
                _responder(
                    salida,
                    identificador,
                    resultado={
                        "content": [
                            {"type": "text", "text": "ERROR: ERROR_INTERNO"}
                        ],
                        "isError": True,
                    },
                )
            return
        if tiene_id:
            _responder(
                salida,
                identificador,
                resultado={
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                resultado,
                                ensure_ascii=False,
                                separators=(",", ":"),
                            ),
                        }
                    ]
                },
            )
        return

    if tiene_id:
        _responder(
            salida,
            identificador,
            error={
                "code": -32601,
                "message": f"Método no soportado: {metodo[:80]}",
            },
        )


def servir() -> int:
    salida = sys.stdout
    for linea in sys.stdin:
        texto = linea.strip()
        if not texto:
            continue
        try:
            mensaje = json.loads(texto)
        except json.JSONDecodeError:
            _responder(
                salida,
                None,
                error={"code": -32700, "message": "Parse error"},
            )
            continue
        if not isinstance(mensaje, dict):
            _responder(
                salida,
                None,
                error={"code": -32600, "message": "Invalid Request"},
            )
            continue
        _procesar(mensaje, salida)
    return 0


def main() -> int:
    try:
        return servir()
    except (BrokenPipeError, KeyboardInterrupt):
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
