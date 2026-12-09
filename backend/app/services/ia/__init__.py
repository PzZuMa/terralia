"""Copiloto de skills por vista (EX-17).

El paquete separa, para poder probarlo sin LLM y sin ORM:

* ``catalogo``: banco de skills como dato, proyección pública y permisos.
* ``hechos``: funciones puras que calculan las cifras en servidor.
* ``prompts``: doctrina, instrucciones y temario, datos revisados.
* ``propuestas``: lista blanca y saneado de lo que propone el modelo.
* ``uso``: trazas en ``ia_uso`` y transparencia de ``/api/ia-uso``.
* ``ejecutar``: orquestación (datos con RLS → hechos → prompt → LLM).
"""
