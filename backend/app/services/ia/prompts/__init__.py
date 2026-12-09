"""Datos de configuración del copiloto (EX-17).

La doctrina, las instrucciones de cada skill y el temario estático del curso
son **datos revisados en el cierre**, no lógica. Se cargan una sola vez al
importar el paquete; no hay E/S por petición.

Desviación documentada del plan: se usa un único ``banco.json`` en lugar de un
``.yml`` por vista. Evita añadir ``PyYAML`` y mantiene el banco completo (26
vistas de oficina y 10 de mesa, 102 skills con la libre ``preguntar``) en un
solo artefacto revisable. Los ``instr`` se transcriben literales de la fuente
(única excepción sancionada al clean-room); de ``Curso`` solo se adapta la
referencia al contexto del navegador, que el servidor ya no acepta.
"""

from __future__ import annotations

import json
from pathlib import Path

_DIRECTORIO = Path(__file__).resolve().parent

with (_DIRECTORIO / "banco.json").open(encoding="utf-8") as fichero:
    BANCO: dict[str, list[dict]] = json.load(fichero)

with (_DIRECTORIO / "curso.json").open(encoding="utf-8") as fichero:
    CURSO_MODULOS: list[dict] = json.load(fichero)

DOCTRINA: str = (_DIRECTORIO / "doctrina.txt").read_text(encoding="utf-8").strip()
