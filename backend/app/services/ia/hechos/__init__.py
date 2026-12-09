"""Registro de hechos deterministas por vista (EX-17).

``calcular`` es el único punto que usa ``ejecutar`` (y el que los tests pueden
sustituir para probar el recorte de DATOS). Las funciones son puras: reciben
los datos ya leídos con RLS y devuelven ``{resumen, datos}``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.services.ia.hechos.comunes import Opciones, dias, euro, num
from app.services.ia.hechos.mesa import (
    hechos_mesa_asistente,
    hechos_mesa_ayuda,
    hechos_mesa_bcf,
    hechos_mesa_cad,
    hechos_mesa_comprobaciones,
    hechos_mesa_escala,
    hechos_mesa_ia,
    hechos_mesa_med,
    hechos_mesa_predim,
    hechos_mesa_terral,
)
from app.services.ia.hechos.oficina import (
    ficha_expediente,
    hechos_actas,
    hechos_certificaciones,
    hechos_clientes,
    hechos_diario,
    hechos_economia,
    hechos_encargos,
    hechos_estudio,
    hechos_expedientes,
    hechos_honorarios,
    hechos_horas,
    hechos_lecciones,
    hechos_licencias,
    hechos_normativa,
    hechos_ordenes,
    hechos_organizacion,
    hechos_panel,
    hechos_panel_precio,
    hechos_peritaciones,
    hechos_tareas,
    hechos_trazas,
    hechos_uso_ia,
    hechos_vacio,
    hechos_vigilancia,
)
from app.services.ia.prompts import CURSO_MODULOS


def hechos_curso(datos: Mapping[str, Any], opciones: Opciones) -> dict[str, Any]:
    """Temario estático del curso como dato del servidor (no del navegador)."""
    return {"resumen": [], "datos": {"curso": CURSO_MODULOS}}


HECHOS = {
    "Panel": hechos_panel,
    "Clientes": hechos_clientes,
    "Encargos": hechos_encargos,
    "Peritaciones": hechos_peritaciones,
    "Expedientes": hechos_expedientes,
    "Ordenes": hechos_ordenes,
    "Certificaciones": hechos_certificaciones,
    "Actas": hechos_actas,
    "Licencias": hechos_licencias,
    "Tareas": hechos_tareas,
    "Honorarios": hechos_honorarios,
    "Economia": hechos_economia,
    "Normativa": hechos_normativa,
    "IADatos": hechos_uso_ia,
    "GuiaMesa": hechos_vacio,
    "Guia": hechos_vacio,
    "Curso": hechos_curso,
    "Lecciones": hechos_lecciones,
    "Estudio": hechos_estudio,
    "DatosEstudio": hechos_vigilancia,
    "Vigilancia": hechos_vigilancia,
    "Horas": hechos_horas,
    "PanelPrecio": hechos_panel_precio,
    "Diario": hechos_diario,
    "Organizacion": hechos_organizacion,
    "Trazas": hechos_trazas,
    "Mesa:Med": hechos_mesa_med,
    "Mesa:Escala": hechos_mesa_escala,
    "Mesa:Comprobaciones": hechos_mesa_comprobaciones,
    "Mesa:IA": hechos_mesa_ia,
    "Mesa:Predim": hechos_mesa_predim,
    "Mesa:BCF": hechos_mesa_bcf,
    "Mesa:CAD": hechos_mesa_cad,
    "Mesa:Terral": hechos_mesa_terral,
    "Mesa:Asistente": hechos_mesa_asistente,
    "Mesa:Ayuda": hechos_mesa_ayuda,
}


def calcular(
    vista: str,
    datos: Mapping[str, Any],
    opciones: Opciones,
    skill_ref: str | None = None,
) -> dict[str, Any]:
    """Hechos de la vista, con la ficha del expediente foco si corresponde."""
    funcion = HECHOS.get(vista)
    hechos = (
        funcion(datos, opciones)
        if funcion is not None
        else {"resumen": [], "datos": {}}
    )

    if (
        opciones.ref_id
        and skill_ref == "expedientes"
        and vista != "Expedientes"
    ):
        expediente = next(
            (
                fila
                for fila in datos.get("expedientes") or []
                if str(fila.get("id")) == opciones.ref_id
            ),
            None,
        )
        if expediente is not None:
            ficha = ficha_expediente(datos, expediente, opciones)
            hechos["datos"] = {**hechos.get("datos", {}), "expedienteFoco": ficha}
            if vista == "Certificaciones":
                pendientes = [
                    certificacion
                    for certificacion in datos.get("certificaciones") or []
                    if str(certificacion.get("expediente_id")) == opciones.ref_id
                    and certificacion.get("estado") == "emitida"
                ]
                total = sum(num(c.get("importe")) for c in pendientes)
                hechos["resumen"] = [
                    *hechos.get("resumen", []),
                    f"Expediente {expediente.get('ref')}: {len(pendientes)} "
                    f"certificaciones emitidas pendientes por {euro(total)}",
                ]
                hechos["datos"]["certificacionesFocoPendientes"] = [
                    {
                        "numero": c.get("numero"),
                        "fecha": str(c.get("fecha") or ""),
                        "importe": num(c.get("importe")),
                        "diasEmitida": dias(c.get("fecha"), opciones.hoy),
                    }
                    for c in pendientes
                ]
    return hechos


__all__ = ["HECHOS", "Opciones", "calcular"]
