"""Servicio de los formularios públicos y su vigilancia (EX-09).

Los códigos son semi-secretos: autorizan el acceso a un formulario sin usuario
de plataforma. Por eso:

* el código de las rutas de datos sale del token firmado (``X-Diag-Session`` /
  ``X-F2-Session``), nunca del cuerpo ni de la query;
* el ledger no guarda el código (solo ruta, método, estado y módulo);
* la tabla de accesos sí lo guarda porque es su vista de administración;
* los códigos no se crean ni revocan por API: se gestionan por seed/SQL (el
  legacy tampoco tenía esas rutas).

«Sección completada» = al menos un valor no vacío (el criterio que usaba el
legacy en Formulario 2). El legacy del diagnóstico contaba claves no vacías de
cada objeto; aquí se unifica en el criterio de F2 y ambos formularios usan la
misma semántica. ``camposPorSeccion`` sí cuenta valores no vacíos por campo.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.estudio_ex09 import (
    DiagnosticoCodigo,
    DiagnosticoRespuesta,
    Formulario2Codigo,
    Formulario2Respuesta,
    FormularioAcceso,
)

SECCIONES_DIAGNOSTICO = (
    "empresa",
    "equipo",
    "actividades",
    "clientes",
    "herramientas",
    "gestion",
    "contabilidad",
    "honorarios",
)
SECCIONES_FORMULARIO2 = (
    "estudio",
    "socios",
    "gastos",
    "clientes",
    "expedientes",
    "encargos",
    "precios",
    "actividad",
)
SECCIONES_POR_FORMULARIO = {
    "diagnostico": SECCIONES_DIAGNOSTICO,
    "formulario2": SECCIONES_FORMULARIO2,
}
TOTAL_SECCIONES = 8
MAX_SECCION_BYTES = 3 * 1024 * 1024
TOPE_ACCESOS = 50
ERROR_INVALIDO = {
    "diagnostico": "DIAG_INVALIDO",
    "formulario2": "F2_INVALIDO",
}
ERROR_CODIGO = {
    "diagnostico": "CODIGO_DIAG_INVALIDO",
    "formulario2": "CODIGO_F2_INVALIDO",
}
ERROR_SESION = {
    "diagnostico": "SESION_DIAG_INVALIDA",
    "formulario2": "SESION_F2_INVALIDA",
}
CLAVES_PELIGROSAS = frozenset({"__proto__", "prototype", "constructor"})


def normalizar_codigo(codigo: Any) -> str:
    return str("" if codigo is None else codigo).strip().upper()


def ahora_iso() -> str:
    return (
        datetime.now(UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _iso(valor: datetime | None) -> str | None:
    if valor is None:
        return None
    return (
        valor.astimezone(UTC)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def buscar_codigo(db: Session, formulario: str, codigo: str):
    modelo = (
        DiagnosticoCodigo if formulario == "diagnostico" else Formulario2Codigo
    )
    return db.scalar(select(modelo).where(modelo.codigo == codigo))


def registrar_acceso(
    db: Session,
    formulario: str,
    codigo: str,
    ok: bool,
    empresa: str | None,
) -> None:
    """Añade el intento de login; es append-only por privilegios."""
    db.add(
        FormularioAcceso(
            formulario=formulario,
            codigo=normalizar_codigo(codigo),
            ok=ok,
            empresa=empresa,
            t=datetime.now(UTC),
            origen="api",
        )
    )
    db.commit()


# ---------------------------------------------------------------------------
# Secciones y validación
# ---------------------------------------------------------------------------


def _valor_no_vacio(valor: Any) -> bool:
    if valor is None or valor == "":
        return False
    if isinstance(valor, (list, dict)) and not valor:
        return False
    return True


def secciones_completadas(
    datos: dict[str, Any], secciones: tuple[str, ...]
) -> int:
    return sum(
        1
        for seccion in secciones
        if isinstance(datos.get(seccion), dict)
        and any(_valor_no_vacio(valor) for valor in datos[seccion].values())
    )


def campos_por_seccion(
    datos: dict[str, Any], secciones: tuple[str, ...]
) -> dict[str, int]:
    resultado: dict[str, int] = {}
    for seccion in secciones:
        contenido = datos.get(seccion)
        if isinstance(contenido, dict):
            resultado[seccion] = sum(
                1 for valor in contenido.values() if _valor_no_vacio(valor)
            )
    return resultado


def _validar_valor(valor: Any, error: str) -> None:
    if valor is None or isinstance(valor, (str, bool, int)):
        return
    if isinstance(valor, float):
        if not math.isfinite(valor):
            raise ErrorApi(400, error)
        return
    if isinstance(valor, list):
        for item in valor:
            if isinstance(item, (dict, list)):
                raise ErrorApi(400, error)
            _validar_valor(item, error)
        return
    raise ErrorApi(400, error)


def validar_datos(datos: Any, error: str) -> dict[str, Any]:
    """Objeto de sección con claves seguras y tipos escalares.

    El contrato de campos vive en el formulario HTML: aquí no se valida campo
    a campo (el legacy tampoco lo hacía), pero sí se rechazan claves
    peligrosas (``__proto__``, ``constructor``, ``_meta``…) y objetos
    anidados, que no forman parte del contrato.
    """
    if not isinstance(datos, dict):
        raise ErrorApi(400, error)
    for clave, valor in datos.items():
        if (
            not isinstance(clave, str)
            or clave.startswith("_")
            or clave in CLAVES_PELIGROSAS
        ):
            raise ErrorApi(400, error)
        _validar_valor(valor, error)
    return datos


def validar_tamano(datos: dict[str, Any]) -> None:
    peso = len(
        json.dumps(datos, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    if peso > MAX_SECCION_BYTES:
        raise ErrorApi(
            413,
            "ITEM_DEMASIADO_GRANDE",
            f"la sección pesa {round(peso / 1024)} KB; el máximo es 3072 KB",
        )


# ---------------------------------------------------------------------------
# Guardado y lectura por código
# ---------------------------------------------------------------------------


def _fila_vigente(db: Session, formulario: str, codigo: str):
    if formulario == "diagnostico":
        fila = db.scalar(
            select(DiagnosticoRespuesta).where(
                DiagnosticoRespuesta.codigo == codigo,
                DiagnosticoRespuesta.archivada.is_(False),
            )
        )
        if fila is None:
            fila = DiagnosticoRespuesta(
                codigo=codigo, datos={}, archivada=False, ronda=0
            )
            db.add(fila)
        return fila

    fila = db.scalar(
        select(Formulario2Respuesta).where(
            Formulario2Respuesta.codigo == codigo
        )
    )
    if fila is None:
        fila = Formulario2Respuesta(codigo=codigo, datos={})
        db.add(fila)
    return fila


def guardar_seccion(
    db: Session,
    formulario: str,
    codigo: str,
    empresa: str,
    seccion: Any,
    datos: Any,
) -> int:
    secciones = SECCIONES_POR_FORMULARIO[formulario]
    error = ERROR_INVALIDO[formulario]
    if not isinstance(seccion, str) or seccion not in secciones:
        raise ErrorApi(400, error)
    validar_datos(datos, error)
    validar_tamano(datos)

    fila = _fila_vigente(db, formulario, codigo)
    actuales = dict(fila.datos or {})
    actuales[seccion] = datos
    completadas = secciones_completadas(actuales, secciones)
    actuales["_meta"] = {
        "codigo": codigo,
        "empresa": empresa,
        "actualizadoEn": ahora_iso(),
        "completadas": completadas,
    }
    fila.datos = actuales
    fila.actualizado_en = datetime.now(UTC)
    db.commit()
    return completadas


def leer_datos(db: Session, formulario: str, codigo: str) -> dict[str, Any]:
    if formulario == "diagnostico":
        fila = db.scalar(
            select(DiagnosticoRespuesta).where(
                DiagnosticoRespuesta.codigo == codigo,
                DiagnosticoRespuesta.archivada.is_(False),
            )
        )
    else:
        fila = db.scalar(
            select(Formulario2Respuesta).where(
                Formulario2Respuesta.codigo == codigo
            )
        )
    return dict(fila.datos or {}) if fila is not None else {}


# ---------------------------------------------------------------------------
# Vigilancia
# ---------------------------------------------------------------------------


def _empresa(datos: dict[str, Any], nombres: dict[str, str], codigo: str) -> str:
    meta = datos.get("_meta")
    if isinstance(meta, dict) and meta.get("empresa"):
        return str(meta["empresa"])
    return nombres.get(codigo) or codigo


def _ultima_actividad(datos: dict[str, Any], fila) -> str | None:
    meta = datos.get("_meta")
    if isinstance(meta, dict) and meta.get("actualizadoEn"):
        return str(meta["actualizadoEn"])
    return _iso(fila.actualizado_en)


def _detalle(datos: dict[str, Any]) -> dict[str, Any]:
    empresa = datos.get("empresa") if isinstance(datos.get("empresa"), dict) else {}
    contabilidad = (
        datos.get("contabilidad")
        if isinstance(datos.get("contabilidad"), dict)
        else {}
    )
    honorarios = (
        datos.get("honorarios")
        if isinstance(datos.get("honorarios"), dict)
        else {}
    )
    actividades = (
        datos.get("actividades")
        if isinstance(datos.get("actividades"), dict)
        else {}
    )
    herramientas = (
        datos.get("herramientas")
        if isinstance(datos.get("herramientas"), dict)
        else {}
    )
    return {
        "nombre": empresa.get("nombre") or None,
        "personas": empresa.get("personas") or None,
        "facturacion": contabilidad.get("facturacionAnual") or None,
        "gastoMensual": contabilidad.get("gastoMensual") or None,
        "metodoHonorarios": honorarios.get("metodoHonorarios") or None,
        "actividadPrincipal": actividades.get("actividadPrincipal") or None,
        "herramientas": herramientas.get("cad") or None,
        "queFalta": herramientas.get("queFalta") or None,
        "comentarioFinal": honorarios.get("comentarioFinal") or None,
    }


def _nombres_codigos(db: Session, formulario: str) -> dict[str, str]:
    modelo = (
        DiagnosticoCodigo if formulario == "diagnostico" else Formulario2Codigo
    )
    return {
        fila.codigo: fila.empresa for fila in db.scalars(select(modelo))
    }


def ultimos_accesos(db: Session, formulario: str) -> list[dict[str, Any]]:
    filas = db.scalars(
        select(FormularioAcceso)
        .where(FormularioAcceso.formulario == formulario)
        .order_by(FormularioAcceso.t.desc(), FormularioAcceso.id.desc())
        .limit(TOPE_ACCESOS)
    )
    return [
        {
            "t": fila.t,
            "codigo": fila.codigo,
            "ok": fila.ok,
            "empresa": fila.empresa,
            "origen": fila.origen,
        }
        for fila in filas
    ]


def vigilancia_diagnostico(db: Session) -> dict[str, Any]:
    nombres = _nombres_codigos(db, "diagnostico")
    filas = list(
        db.scalars(
            select(DiagnosticoRespuesta).where(
                DiagnosticoRespuesta.archivada.is_(False)
            )
        )
    )
    diagnosticos = []
    for fila in filas:
        datos = dict(fila.datos or {})
        diagnosticos.append(
            {
                "codigo": fila.codigo,
                "empresa": _empresa(datos, nombres, fila.codigo),
                "seccionesCompletadas": secciones_completadas(
                    datos, SECCIONES_DIAGNOSTICO
                ),
                "totalSecciones": TOTAL_SECCIONES,
                "ultimaActividad": _ultima_actividad(datos, fila),
                "detalle": _detalle(datos),
                "camposPorSeccion": campos_por_seccion(
                    datos, SECCIONES_DIAGNOSTICO
                ),
                "datosCompletos": datos,
            }
        )
    diagnosticos.sort(
        key=lambda item: (
            item["ultimaActividad"] or "",
            item["codigo"],
        ),
        reverse=True,
    )
    return {
        "ok": True,
        "diagnosticos": diagnosticos,
        "accesos": ultimos_accesos(db, "diagnostico"),
    }


def vigilancia_formulario2(db: Session) -> dict[str, Any]:
    nombres = _nombres_codigos(db, "formulario2")
    filas = list(db.scalars(select(Formulario2Respuesta)))
    formularios = []
    for fila in filas:
        datos = dict(fila.datos or {})
        socios = datos.get("socios") if isinstance(datos.get("socios"), dict) else {}
        expedientes = (
            datos.get("expedientes")
            if isinstance(datos.get("expedientes"), dict)
            else {}
        )
        precios = (
            datos.get("precios") if isinstance(datos.get("precios"), dict) else {}
        )
        formularios.append(
            {
                "codigo": fila.codigo,
                "empresa": _empresa(datos, nombres, fila.codigo),
                "seccionesCompletadas": secciones_completadas(
                    datos, SECCIONES_FORMULARIO2
                ),
                "totalSecciones": TOTAL_SECCIONES,
                "ultimaActividad": _ultima_actividad(datos, fila),
                "retribucionObjetivo": socios.get("retribucionObjetivo") or None,
                "pendienteCobro": expedientes.get("pendienteCobro") or None,
                "valorHora": precios.get("valorHora") or None,
            }
        )
    formularios.sort(
        key=lambda item: (
            item["ultimaActividad"] or "",
            item["codigo"],
        ),
        reverse=True,
    )
    return {"ok": True, "formularios": formularios}


def admin_diagnostico(db: Session) -> dict[str, Any]:
    filas = db.scalars(
        select(DiagnosticoRespuesta).where(
            DiagnosticoRespuesta.archivada.is_(False)
        )
    )
    diagnosticos = []
    for fila in filas:
        datos = dict(fila.datos or {})
        meta = datos.get("_meta")
        meta = meta if isinstance(meta, dict) else {}
        diagnosticos.append(
            {
                "codigo": fila.codigo,
                "empresa": meta.get("empresa") or fila.codigo,
                "completadas": secciones_completadas(
                    datos, SECCIONES_DIAGNOSTICO
                ),
                "actualizadoEn": meta.get("actualizadoEn")
                or _iso(fila.actualizado_en),
                "datos": datos,
            }
        )
    diagnosticos.sort(key=lambda item: item["codigo"])
    return {"ok": True, "diagnosticos": diagnosticos}
