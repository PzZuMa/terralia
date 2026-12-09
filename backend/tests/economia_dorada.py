"""Dataset dorado de economía (EX-13) — dato de contrato, no un test.

Se transcribe como dato sancionado el fixture de la fuente anterior: el equipo
está elegido para que las cuentas se puedan hacer a mano y las fórmulas
H-bis queden clavadas al céntimo.

* socio 60 000 € · 1 200 h → coste 60 000 (sin SS de empresa)
* colaborador 30 000 € + 2 000 € de bonificación · 1 400 h → SS 35 % =
  10 500 → coste 42 500
* admin 24 000 € · 1 600 h (estructura, fuera de los directos) → coste 32 400
* costes directos = 60 000 · 2/3 + 42 500 = 82 500
* horas directas = 1 200 · 2/3 + 1 400 = 2 200
* coste/hora = 82 500 / 2 200 = 37,50 €/h
* suelo (CE 25 %) = 37,5 / 0,75 = 50,00 €/h
* mínimo (CE 25 + BB 10 %) = 37,5 / 0,65 = 57,69 €/h
"""

from __future__ import annotations

EQUIPO_DORADO = {
    "reglas": {"ssPct": 0.35, "fraccionDGSocios": 1 / 3},
    "equipo": [
        {
            "nombre": "Socio A",
            "categoria": "socio",
            "brutoAnual": 60000,
            "bonificacion": 0,
            "horasAnio": 1200,
        },
        {
            "nombre": "Colab B",
            "categoria": "colaborador",
            "brutoAnual": 30000,
            "bonificacion": 2000,
            "horasAnio": 1400,
        },
        {
            "nombre": "Admin C",
            "categoria": "admin",
            "brutoAnual": 24000,
            "bonificacion": 0,
            "horasAnio": 1600,
        },
    ],
}

# Valores sellados del fixture (céntimo a céntimo).
VALORES_DORADOS = {
    "costeSocios": 60000.0,
    "costeColab": 42500.0,
    "costeAdmin": 32400.0,
    "costesDirectos": 82500.0,
    "horasDirectas": 2200,
    "costeHoraDirecto": 37.5,
    "sueloHora": 50.0,
    "minimoHora": 57.69,
}

# Ejemplo de honorarios del contrato: CD=8 000, CE=30 %, BB=30 %
# → H = 8 000 / (1 − 0,30 − 0,30) = 20 000; CE = 6 000; BB = 6 000.
# Las horas (10 semanas × 5 días × 8 h = 400 h) dan un coste medio de 20 €/h
# y un colchón de 300 h (BB 6 000 / 20), fijado con un decimal.
HONORARIOS_EJEMPLO = {
    "porcentajes": {"cd": 40, "ce": 30, "bb": 30},
    "fases": [
        {
            "nombre": "Proyecto",
            "semanas": 10,
            "lineas": [
                {
                    "rol": "Arquitecto",
                    "semanas": 10,
                    "diasSemana": 5,
                    "horasDia": 8,
                    "costeHora": 20,
                }
            ],
        }
    ],
}

VALORES_HONORARIOS = {
    "cd": 8000.0,
    "h": 20000.0,
    "ceE": 6000.0,
    "bbE": 6000.0,
    "horasTotales": 400.0,
    "costeHoraMedio": 20.0,
    "sueloNegociacion": 14000.0,
    "horasColchon": 300.0,
}

# Documento mínimo para ejercitar ventas, presupuesto, tesorería y KPI. Se
# usa en los tests de cálculo; no es la semilla del plan (esa vive en el
# servicio y se fija aparte, campo a campo).
DOCUMENTO_CALCULO = {
    "anyo": 2026,
    "reglas": {"ssPct": 0.35, "fraccionDGSocios": 1 / 3},
    "equipo": EQUIPO_DORADO["equipo"],
    "ventas": [
        {
            "linea": "Proyectos",
            "nombre": "Obra A",
            "contratado": 10000,
            "enGestion": 4000,
            "pctExito": 50,
            "colabEstructuras": 500,
            "colabInstalaciones": 0,
            "colabMediciones": 0,
            "colabOtros": 0,
        }
    ],
    "presupuesto": [
        {"grupo": "A", "cuenta": "705", "concepto": "Proyectos", "importe": 43000},
        {
            "grupo": "B",
            "cuenta": "607",
            "concepto": "Colaboradores",
            "importe": 10000,
        },
        {"grupo": "D", "cuenta": "621", "concepto": "Alquileres", "importe": 24060},
    ],
    "tesoreria": {
        "gastos": [{"nombre": "Alquiler", "meses": [1000] + [0] * 11}],
        "ingresos": [{"nombre": "Cliente", "meses": [0] * 5 + [5000] + [0] * 6}],
    },
    "honorarios": HONORARIOS_EJEMPLO,
    "propuesta": {
        "exclusiones": "Exclusiones de prueba",
        "formaPago": "Pago por fases",
        "validez": "Un mes",
        "observaciones": "Observaciones de prueba",
    },
}
