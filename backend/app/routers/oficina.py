"""Rutas de oficina: clientes, expedientes y encargos (EX-04).

Mismas rutas que el legacy (``/api/oficina/<colección>``) y misma forma de
respuesta. El asiento sale siempre de ``get_tenant_context``; la query
``asiento`` se ignora a propósito.

El gate humano de EX-03 ya actúa como dependencia global sobre estos DELETE:
aquí no se duplica ninguna comprobación de la cabecera.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.api.deps import TenantContext, get_tenant_context
from app.core.errores import ErrorApi
from app.models.oficina import Cliente, Encargo, Expediente
from app.models.oficina_ex05 import Acta, Certificacion, Licencia, Orden
from app.models.oficina_ex06 import Apunte, Leccion, Peritacion, Tarea
from app.schemas.oficina import (
    EnvoltorioCliente,
    EnvoltorioClienteEdicion,
    EnvoltorioEncargo,
    EnvoltorioEncargoEdicion,
    EnvoltorioExpediente,
    EnvoltorioExpedienteEdicion,
    ItemCliente,
    ItemEncargo,
    ItemExpediente,
    ListaClientes,
    ListaEncargos,
    ListaExpedientes,
    RespuestaOk,
)
from app.schemas.oficina_ex05 import (
    EnvoltorioActa,
    EnvoltorioActaEdicion,
    EnvoltorioCertificacion,
    EnvoltorioCertificacionEdicion,
    EnvoltorioLicencia,
    EnvoltorioLicenciaEdicion,
    EnvoltorioOrden,
    EnvoltorioOrdenEdicion,
    ItemActa,
    ItemCertificacion,
    ItemLicencia,
    ItemOrden,
    ListaActas,
    ListaCertificaciones,
    ListaLicencias,
    ListaOrdenes,
    RespuestaHechos,
)
from app.schemas.oficina_ex06 import (
    EnvoltorioApunte,
    EnvoltorioApunteEdicion,
    EnvoltorioLeccion,
    EnvoltorioLeccionEdicion,
    EnvoltorioPeritacion,
    EnvoltorioPeritacionEdicion,
    EnvoltorioTarea,
    EnvoltorioTareaEdicion,
    ItemApunte,
    ItemLeccion,
    ItemPeritacion,
    ItemTarea,
    ListaApuntes,
    ListaLecciones,
    ListaPeritaciones,
    ListaTareas,
    RespuestaLeccionATarea,
    TareaRead,
)
from app.services.hechos_oficina import (
    como_dict,
    hechos_certificaciones,
    hechos_licencias,
)
from app.services.oficina import (
    actualizar,
    aplicar_leccion_a_tarea,
    borrar,
    crear,
    listar,
    validar_peso,
)

router = APIRouter(prefix="/api/oficina", tags=["oficina"])


def _id_o_404(valor: str) -> uuid.UUID:
    """Un id malformado se comporta como inexistente: no se revela ni propaga."""
    try:
        return uuid.UUID(valor)
    except (TypeError, ValueError):
        raise ErrorApi(404, "ITEM_NO_EXISTE") from None


# ---------------------------------------------------------------------------
# Clientes
# ---------------------------------------------------------------------------


@router.get("/clientes", response_model=ListaClientes)
def listar_clientes(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Cliente)}


@router.post("/clientes", response_model=ItemCliente)
def crear_cliente(
    payload: EnvoltorioCliente,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Cliente, context.asiento_id, payload.item, context.user),
    }


@router.put("/clientes/{item_id}", response_model=ItemCliente)
def actualizar_cliente(
    item_id: str,
    payload: EnvoltorioClienteEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(context.db, Cliente, _id_o_404(item_id), payload.item, context.user),
    }


@router.delete("/clientes/{item_id}", response_model=RespuestaOk)
def borrar_cliente(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Cliente, _id_o_404(item_id))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Expedientes
# ---------------------------------------------------------------------------


@router.get("/expedientes", response_model=ListaExpedientes)
def listar_expedientes(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Expediente)}


@router.post("/expedientes", response_model=ItemExpediente)
def crear_expediente(
    payload: EnvoltorioExpediente,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Expediente, context.asiento_id, payload.item, context.user),
    }


@router.put("/expedientes/{item_id}", response_model=ItemExpediente)
def actualizar_expediente(
    item_id: str,
    payload: EnvoltorioExpedienteEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(
            context.db, Expediente, _id_o_404(item_id), payload.item
        ),
    }


@router.delete("/expedientes/{item_id}", response_model=RespuestaOk)
def borrar_expediente(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Expediente, _id_o_404(item_id))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Encargos
# ---------------------------------------------------------------------------


@router.get("/encargos", response_model=ListaEncargos)
def listar_encargos(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Encargo)}


@router.post("/encargos", response_model=ItemEncargo)
def crear_encargo(
    payload: EnvoltorioEncargo,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Encargo, context.asiento_id, payload.item, context.user),
    }


@router.put("/encargos/{item_id}", response_model=ItemEncargo)
def actualizar_encargo(
    item_id: str,
    payload: EnvoltorioEncargoEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(context.db, Encargo, _id_o_404(item_id), payload.item, context.user),
    }


@router.delete("/encargos/{item_id}", response_model=RespuestaOk)
def borrar_encargo(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Encargo, _id_o_404(item_id))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Órdenes (EX-05)
# ---------------------------------------------------------------------------


@router.get("/ordenes", response_model=ListaOrdenes)
def listar_ordenes(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Orden)}


@router.post("/ordenes", response_model=ItemOrden)
def crear_orden(
    payload: EnvoltorioOrden,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Orden, context.asiento_id, payload.item, context.user),
    }


@router.put("/ordenes/{item_id}", response_model=ItemOrden)
def actualizar_orden(
    item_id: str,
    payload: EnvoltorioOrdenEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(context.db, Orden, _id_o_404(item_id), payload.item, context.user),
    }


@router.delete("/ordenes/{item_id}", response_model=RespuestaOk)
def borrar_orden(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Orden, _id_o_404(item_id))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Certificaciones (EX-05)
# ---------------------------------------------------------------------------


@router.get("/certificaciones", response_model=ListaCertificaciones)
def listar_certificaciones(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Certificacion)}


@router.post("/certificaciones", response_model=ItemCertificacion)
def crear_certificacion(
    payload: EnvoltorioCertificacion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Certificacion, context.asiento_id, payload.item, context.user),
    }


@router.put("/certificaciones/{item_id}", response_model=ItemCertificacion)
def actualizar_certificacion(
    item_id: str,
    payload: EnvoltorioCertificacionEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(
            context.db, Certificacion, _id_o_404(item_id), payload.item
        ),
    }


@router.delete("/certificaciones/{item_id}", response_model=RespuestaOk)
def borrar_certificacion(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Certificacion, _id_o_404(item_id))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Actas (EX-05)
# ---------------------------------------------------------------------------


@router.get("/actas", response_model=ListaActas)
def listar_actas(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Acta)}


@router.post("/actas", response_model=ItemActa)
def crear_acta(
    payload: EnvoltorioActa,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Acta, context.asiento_id, payload.item, context.user),
    }


@router.put("/actas/{item_id}", response_model=ItemActa)
def actualizar_acta(
    item_id: str,
    payload: EnvoltorioActaEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(context.db, Acta, _id_o_404(item_id), payload.item, context.user),
    }


@router.delete("/actas/{item_id}", response_model=RespuestaOk)
def borrar_acta(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Acta, _id_o_404(item_id))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Licencias (EX-05; en el legacy ES la colección de trámites)
# ---------------------------------------------------------------------------


@router.get("/licencias", response_model=ListaLicencias)
def listar_licencias(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Licencia)}


@router.post("/licencias", response_model=ItemLicencia)
def crear_licencia(
    payload: EnvoltorioLicencia,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Licencia, context.asiento_id, payload.item, context.user),
    }


@router.put("/licencias/{item_id}", response_model=ItemLicencia)
def actualizar_licencia(
    item_id: str,
    payload: EnvoltorioLicenciaEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(context.db, Licencia, _id_o_404(item_id), payload.item, context.user),
    }


@router.delete("/licencias/{item_id}", response_model=RespuestaOk)
def borrar_licencia(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Licencia, _id_o_404(item_id))
    return {"ok": True}


# ---------------------------------------------------------------------------
# Hechos deterministas (EX-05)
# ---------------------------------------------------------------------------


@router.get("/hechos", response_model=RespuestaHechos)
def hechos(context: TenantContext = Depends(get_tenant_context)):
    """Hechos de licencias y certificaciones calculados en servidor.

    No es el panel de EX-08: solo los tres hechos de este paquete, para que el
    cliente no duplique >60 días, tramos ni DSO.
    """
    licencias = [
        como_dict(fila)
        for fila in context.db.scalars(
            select(Licencia).order_by(Licencia.creado_en, Licencia.id)
        )
    ]
    certificaciones = [
        como_dict(fila)
        for fila in context.db.scalars(
            select(Certificacion).order_by(Certificacion.creado_en, Certificacion.id)
        )
    ]
    return {
        "ok": True,
        "licencias": hechos_licencias(licencias),
        "certificaciones": hechos_certificaciones(certificaciones),
    }


# ---------------------------------------------------------------------------
# Tareas, lecciones, peritaciones y apuntes (EX-06)
# ---------------------------------------------------------------------------


@router.get("/tareas", response_model=ListaTareas)
def listar_tareas(context: TenantContext = Depends(get_tenant_context)):
    return {
        "ok": True,
        "items": [TareaRead.desde(fila) for fila in listar(context.db, Tarea)],
    }


@router.post("/tareas", response_model=ItemTarea)
def crear_tarea(
    payload: EnvoltorioTarea,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": TareaRead.desde(
            crear(context.db, Tarea, context.asiento_id, payload.item, context.user)
        ),
    }


@router.put("/tareas/{item_id}", response_model=ItemTarea)
def actualizar_tarea(
    item_id: str,
    payload: EnvoltorioTareaEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": TareaRead.desde(
            actualizar(context.db, Tarea, _id_o_404(item_id), payload.item, context.user)
        ),
    }


@router.delete("/tareas/{item_id}", response_model=RespuestaOk)
def borrar_tarea(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Tarea, _id_o_404(item_id))
    return {"ok": True}


@router.get("/lecciones", response_model=ListaLecciones)
def listar_lecciones(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Leccion)}


@router.post("/lecciones", response_model=ItemLeccion)
def crear_leccion(
    payload: EnvoltorioLeccion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Leccion, context.asiento_id, payload.item, context.user),
    }


@router.put("/lecciones/{item_id}", response_model=ItemLeccion)
def actualizar_leccion(
    item_id: str,
    payload: EnvoltorioLeccionEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(
            context.db, Leccion, _id_o_404(item_id), payload.item
        ),
    }


@router.delete("/lecciones/{item_id}", response_model=RespuestaOk)
def borrar_leccion(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Leccion, _id_o_404(item_id))
    return {"ok": True}


@router.post("/lecciones/{item_id}/tarea", response_model=RespuestaLeccionATarea)
def convertir_leccion_en_tarea(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    """Acción «→ Tarea» del legacy, como una única operación de servidor."""
    tarea, leccion = aplicar_leccion_a_tarea(
        context.db, context.asiento_id, _id_o_404(item_id), context.user
    )
    return {"ok": True, "tarea": TareaRead.desde(tarea), "leccion": leccion}


@router.get("/peritaciones", response_model=ListaPeritaciones)
def listar_peritaciones(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Peritacion)}


@router.post("/peritaciones", response_model=ItemPeritacion)
def crear_peritacion(
    payload: EnvoltorioPeritacion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Peritacion, context.asiento_id, payload.item, context.user),
    }


@router.put("/peritaciones/{item_id}", response_model=ItemPeritacion)
def actualizar_peritacion(
    item_id: str,
    payload: EnvoltorioPeritacionEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(
            context.db, Peritacion, _id_o_404(item_id), payload.item
        ),
    }


@router.delete("/peritaciones/{item_id}", response_model=RespuestaOk)
def borrar_peritacion(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Peritacion, _id_o_404(item_id))
    return {"ok": True}


@router.get("/apuntes", response_model=ListaApuntes)
def listar_apuntes(context: TenantContext = Depends(get_tenant_context)):
    return {"ok": True, "items": listar(context.db, Apunte)}


@router.post("/apuntes", response_model=ItemApunte)
def crear_apunte(
    payload: EnvoltorioApunte,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": crear(context.db, Apunte, context.asiento_id, payload.item, context.user),
    }


@router.put("/apuntes/{item_id}", response_model=ItemApunte)
def actualizar_apunte(
    item_id: str,
    payload: EnvoltorioApunteEdicion,
    context: TenantContext = Depends(get_tenant_context),
):
    validar_peso(payload.item)
    return {
        "ok": True,
        "item": actualizar(context.db, Apunte, _id_o_404(item_id), payload.item, context.user),
    }


@router.delete("/apuntes/{item_id}", response_model=RespuestaOk)
def borrar_apunte(
    item_id: str,
    context: TenantContext = Depends(get_tenant_context),
):
    borrar(context.db, Apunte, _id_o_404(item_id))
    return {"ok": True}
