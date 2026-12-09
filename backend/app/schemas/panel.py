"""Esquemas de respuesta del Panel de la oficina (EX-08).

El panel es un GET de solo lectura que devuelve **hechos ya calculados**. Los
nombres conservan el estilo del legacy (``encargosTop``, ``tareas7d``,
``diasEmitida``) para que EX-17 consuma los mismos campos. Los importes viajan
como números JSON (``float``), nunca como cadenas.
"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel


class FilaTarea(BaseModel):
    id: str | None
    titulo: str
    vence: str | None
    estado: str
    expedienteId: str | None
    expediente: str | None
    vencida: bool
    retrasoDias: int | None


class FilaCertificacion(BaseModel):
    id: str | None
    numero: str
    fecha: str | None
    importe: float
    diasEmitida: int | None
    tramo: str
    expedienteId: str | None
    expediente: str | None


class FilaTramite(BaseModel):
    id: str | None
    tramite: str
    organismo: str | None
    estado: str
    fechaSolicitud: str | None
    diasDesdeSolicitud: int | None
    refExpediente: str | None
    expedienteId: str | None
    atascada: bool
    expediente: str | None


class FilaEncargo(BaseModel):
    id: str | None
    titulo: str
    cliente: str | None
    tipo: str | None
    estado: str
    importe: float
    probabilidad: int
    ponderado: int
    fecha: str | None
    diasDesdeFecha: int | None


class FilaExpediente(BaseModel):
    id: str | None
    ref: str | None
    titulo: str | None
    estado: str | None
    diasDesdeUltimaActa: int | None


class MesCertificaciones(BaseModel):
    mes: str
    cobradas: float
    emitidas: float


class TarjetasPanel(BaseModel):
    expedientes: int
    enObra: int
    clientes: int
    encargosEnJuego: int
    ponderado: int


class TareasPanel(BaseModel):
    abiertas: int
    vencidas: int
    proximas7dias: int
    sinFecha: int
    enCurso: int
    lista: list[FilaTarea]


class CobrosPanel(BaseModel):
    emitidas: int
    totalPendiente: float
    antiguedad: dict[str, float]


class EncargosPanel(BaseModel):
    enJuego: int
    ganados: int
    perdidos: int
    tasaExito: int | None
    ponderado: int
    propuestasSinRespuesta30d: list[FilaEncargo]


class ParteDelDia(BaseModel):
    hoy: str
    conteos: dict[str, int | float]
    tareasHoy: list[FilaTarea]
    tareasVencidas: list[FilaTarea]
    cobrosPendientes: list[FilaCertificacion]
    tramitesAtascados: list[FilaTramite]
    encargosTop: list[FilaEncargo]


class Riesgos(BaseModel):
    conteos: dict[str, int | float]
    tareasVencidas: list[FilaTarea]
    tareas7d: list[FilaTarea]
    cobrosPorTramo: dict[str, float]
    tramitesAtascados: list[FilaTramite]
    expedientesEnObraSinActa30d: list[FilaExpediente]
    propuestasSinRespuesta30d: list[FilaEncargo]


class PlanSemanal(BaseModel):
    hoy: str
    desde: str
    hasta: str
    conteos: dict[str, int | float]
    tareasVencidas: list[FilaTarea]
    tareas7d: list[FilaTarea]
    cobrosPendientes: list[FilaCertificacion]
    tramitesAtascados: list[FilaTramite]
    expedientesEnObraSinActa30d: list[FilaExpediente]


class IndicadoresPanel(BaseModel):
    parteDelDia: ParteDelDia
    riesgos: Riesgos
    planSemanal: PlanSemanal


class PanelRespuesta(BaseModel):
    ok: bool = True
    hoy: date
    generadoEn: datetime
    tarjetas: TarjetasPanel
    tareas: TareasPanel
    cobros: CobrosPanel
    certificacionesPorMes: list[MesCertificaciones]
    encargos: EncargosPanel
    tareasVencidas: list[FilaTarea]
    tareas7d: list[FilaTarea]
    cobrosPendientes: list[FilaCertificacion]
    tramitesAtascados: list[FilaTramite]
    encargosTop: list[FilaEncargo]
    enObraSinActa30d: list[FilaExpediente]
    indicadores: IndicadoresPanel
