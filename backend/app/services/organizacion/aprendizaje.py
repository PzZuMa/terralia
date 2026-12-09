"""Aprendizaje de dirección derivado de decisiones reales (EX-20).

No hay tabla de patrones: ``org_patrones`` se decidió **no persistir**. Los
patrones se calculan en cada lectura desde ``org_bandeja`` (máximo 500 filas
por la retención), que es la misma decisión del legacy. Persistirlos habría
duplicado la fuente de verdad y los habría dejado obsoletos en cuanto se
decidiera una propuesta nueva.

Todo aprendizaje lleva su evidencia y solo se refiere a decisiones humanas
(aplicadas o descartadas). La organización **recomienda**; el cambio de
cadencia exige un clic humano.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.services.organizacion.departamentos import clave_ajuste, tarea_por_clave

MAX_APRENDIZAJES = 12
DIAS_VENTANA = 30
DIAS_LENTO = 7
MIN_DECISIONES = 10


def _momento(valor: Any) -> datetime | None:
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=UTC)
    if isinstance(valor, str) and valor.strip():
        try:
            momento = datetime.fromisoformat(valor.replace("Z", "+00:00"))
        except ValueError:
            return None
        return momento if momento.tzinfo else momento.replace(tzinfo=UTC)
    return None


def pct(si: int, total: int) -> float | None:
    return round(si * 1000 / total) / 10 if total else None


def fila_vacia() -> dict[str, Any]:
    return {
        "generadas": 0,
        "aplicadas": 0,
        "descartadas": 0,
        "pendientes": 0,
        "dias": [],
        "dec30": {"si": 0, "no": 0},
        "dec60": {"si": 0, "no": 0},
    }


def clave_skill(fila: dict[str, Any]) -> str:
    origen = fila.get("origen") if isinstance(fila.get("origen"), dict) else {}
    skill = origen.get("skill") or (
        "agente" if origen.get("agente") else fila.get("departamento") or "?"
    )
    vista = origen.get("vista")
    return f"{vista}/{skill}" if vista else str(skill)


def por_skill_desde_filas(
    filas: list[dict[str, Any]], ahora: datetime | None = None
) -> dict[str, dict[str, Any]]:
    ahora = ahora or datetime.now(UTC)
    acumulado: dict[str, dict[str, Any]] = {}
    for fila in filas:
        clave = clave_skill(fila)
        cubo = acumulado.setdefault(clave, fila_vacia())
        cubo["generadas"] += 1
        estado = fila.get("estado")
        if estado in ("aplicada", "descartada"):
            decidido = _momento(fila.get("decidido_en")) or ahora
            ventana = (
                cubo["dec30"]
                if decidido >= ahora - timedelta(days=DIAS_VENTANA)
                else cubo["dec60"]
                if decidido >= ahora - timedelta(days=2 * DIAS_VENTANA)
                else None
            )
            if ventana is not None:
                ventana["si" if estado == "aplicada" else "no"] += 1
            if estado == "aplicada":
                cubo["aplicadas"] += 1
                creado = _momento(fila.get("creado_en"))
                if creado is not None:
                    cubo["dias"].append(
                        max(0, round((decidido - creado).total_seconds() / 86400))
                    )
            else:
                cubo["descartadas"] += 1
        else:
            cubo["pendientes"] += 1
    return acumulado


def aprender(por_skill: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Patrones con evidencia; como máximo 12, en el orden de la bandeja."""
    aprendizajes: list[dict[str, Any]] = []
    for skill, cubo in por_skill.items():
        aplicadas = int(cubo.get("aplicadas") or 0)
        descartadas = int(cubo.get("descartadas") or 0)
        decididas = aplicadas + descartadas
        tasa = pct(aplicadas, decididas)
        if decididas >= MIN_DECISIONES and tasa is not None and tasa >= 70:
            aprendizajes.append(
                {
                    "tipo": "estrella",
                    "skill": skill,
                    "texto": (
                        f"«{skill}»: {tasa}% de sus {decididas} propuestas se "
                        "aplican — sube su cadencia o pídele más"
                    ),
                    "evidencia": {
                        "aplicadas": aplicadas,
                        "decididas": decididas,
                        "tasa": tasa,
                    },
                }
            )
        elif decididas >= MIN_DECISIONES and tasa is not None and tasa < 20:
            aprendizajes.append(
                {
                    "tipo": "ruido",
                    "skill": skill,
                    "texto": (
                        f"«{skill}»: solo {tasa}% de {decididas} se aplican — "
                        "baja su cadencia o afínala"
                    ),
                    "evidencia": {
                        "aplicadas": aplicadas,
                        "decididas": decididas,
                        "tasa": tasa,
                    },
                }
            )

        dec30 = cubo.get("dec30") or {"si": 0, "no": 0}
        dec60 = cubo.get("dec60") or {"si": 0, "no": 0}
        total30 = int(dec30.get("si") or 0) + int(dec30.get("no") or 0)
        total60 = int(dec60.get("si") or 0) + int(dec60.get("no") or 0)
        tasa30 = pct(int(dec30.get("si") or 0), total30)
        tasa60 = pct(int(dec60.get("si") or 0), total60)
        if (
            tasa30 is not None
            and tasa60 is not None
            and total30 >= 5
            and total60 >= 5
            and abs(tasa30 - tasa60) >= 25
        ):
            aprendizajes.append(
                {
                    "tipo": "mejora" if tasa30 > tasa60 else "empeora",
                    "skill": skill,
                    "texto": (
                        f"«{skill}» {('mejora' if tasa30 > tasa60 else 'empeora')}: "
                        f"{tasa60}% el mes pasado → {tasa30}% este mes"
                    ),
                    "evidencia": {"tasa30": tasa30, "tasa60": tasa60},
                }
            )

        pendientes = int(cubo.get("pendientes") or 0)
        if pendientes >= 10:
            aprendizajes.append(
                {
                    "tipo": "atasco",
                    "skill": skill,
                    "texto": (
                        f"«{skill}» acumula {pendientes} propuestas sin decidir — "
                        "10 minutos de bandeja"
                    ),
                    "evidencia": {"pendientes": pendientes},
                }
            )

        dias = list(cubo.get("dias") or [])
        if len(dias) >= MIN_DECISIONES:
            media = round(sum(dias) * 10 / len(dias)) / 10
            if media >= DIAS_LENTO:
                aprendizajes.append(
                    {
                        "tipo": "lento",
                        "skill": skill,
                        "texto": (
                            f"Las propuestas de «{skill}» tardan {media} días de "
                            "media en decidirse"
                        ),
                        "evidencia": {"diasMedios": media, "decisiones": len(dias)},
                    }
                )
    return aprendizajes[:MAX_APRENDIZAJES]


def metricas(
    filas: list[dict[str, Any]],
    *,
    ajustes: dict[str, str] | None = None,
    ahora: datetime | None = None,
) -> dict[str, Any]:
    """``skills``, ``avisos``, ``aprendizajes`` y ``progreso`` de la bandeja."""
    ahora = ahora or datetime.now(UTC)
    por_skill = por_skill_desde_filas(filas, ahora)
    skills: list[dict[str, Any]] = []
    avisos: list[str] = []
    for skill, cubo in por_skill.items():
        aplicadas = int(cubo["aplicadas"])
        descartadas = int(cubo["descartadas"])
        decididas = aplicadas + descartadas
        dias = cubo["dias"]
        fila = {
            "skill": skill,
            "generadas": int(cubo["generadas"]),
            "aplicadas": aplicadas,
            "descartadas": descartadas,
            "pendientes": int(cubo["pendientes"]),
            "diasMedios": (
                round(sum(dias) * 10 / len(dias)) / 10 if dias else None
            ),
            "tasaAplicacion": pct(aplicadas, decididas),
        }
        skills.append(fila)
        if (
            decididas >= MIN_DECISIONES
            and fila["tasaAplicacion"] is not None
            and fila["tasaAplicacion"] < 20
        ):
            avisos.append(
                f"Skill {skill}: {fila['generadas']} propuestas, "
                f"{fila['tasaAplicacion']}% aplicadas — considera bajar su cadencia"
            )
    skills.sort(key=lambda fila: fila["generadas"], reverse=True)

    aprendizajes = aprender(por_skill)
    ajustes = ajustes or {}
    for aprendizaje in aprendizajes:
        if aprendizaje["tipo"] not in ("estrella", "ruido"):
            continue
        tarea = tarea_por_clave(aprendizaje["skill"])
        if tarea is None:
            continue
        aprendizaje["accion"] = {
            "clave": clave_ajuste(tarea),
            "cadencia": ajustes.get(aprendizaje["skill"]) or tarea["cadencia"],
            "direccion": "subir" if aprendizaje["tipo"] == "estrella" else "bajar",
        }

    decididas_total = sum(
        int(cubo["aplicadas"]) + int(cubo["descartadas"]) for cubo in por_skill.values()
    )
    progreso = (
        {
            "decididas": decididas_total,
            "objetivo": MIN_DECISIONES,
            "texto": (
                f"llevas {decididas_total} decisiones aplicadas o descartadas; "
                f"el primer patrón aparece a las {MIN_DECISIONES}"
            ),
        }
        if decididas_total < MIN_DECISIONES
        else None
    )
    return {
        "skills": skills,
        "avisos": avisos,
        "aprendizajes": aprendizajes,
        "progreso": progreso,
    }
