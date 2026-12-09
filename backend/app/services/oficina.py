"""Servicio de oficina: CRUD y búsqueda global (EX-04).

La lógica de negocio vive aquí, nunca en el cliente:

* el asiento lo pone la dependencia de sesión; ninguna función lo acepta desde
  la query ni desde el cuerpo;
* ``expedientes.clienteId`` se valida contra los clientes visibles para el
  asiento. Un cliente inexistente y uno de otro asiento producen la misma
  respuesta 404 ``CLIENTE_NO_EXISTE``;
* el tope de 3 MB se mide sobre el ítem JSON normalizado (UTF-8), no sobre el
  cuerpo HTTP completo;
* la búsqueda pliega mayúsculas y acentos con NFD en Python, sin depender de la
  extensión ``unaccent`` (no está instalada en este PostgreSQL). Reproduce el
  orden del legacy: clientes, expedientes y encargos, con 30 resultados como
  máximo.
"""

from __future__ import annotations

import json
import unicodedata
import uuid

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errores import ErrorApi
from app.models.asiento import utcnow
from app.models.mesa_ex10 import Proyecto
from app.models.oficina import Cliente, Encargo, Expediente
from app.models.oficina_ex05 import Acta, Certificacion, Licencia, Orden
from app.models.oficina_ex06 import Apunte, Leccion, Peritacion, Tarea
from app.models.user import User
from app.services.auditoria_usuario import marcar_actualizacion, marcar_creacion

MAX_ITEM_BYTES = 3 * 1024 * 1024
CAMPOS_NO_MUTABLES = {"id", "asiento_id", "creado_en", "actualizado_en"}

# Colecciones cuya referencia a expediente se valida al escribir.
MODELOS_CON_EXPEDIENTE = (
    Orden,
    Certificacion,
    Acta,
    Licencia,
    Tarea,
    Leccion,
    Peritacion,
    Apunte,
)

# Orden del legacy: clientes → expedientes → encargos → peritaciones → tareas →
# certificaciones → actas → órdenes → licencias → honorarios → lecciones.
# El hueco de honorarios sigue visible: pertenece a EX-13.
COLECCIONES_BUSQUEDA = (
    ("Clientes", "clientes", Cliente, ("nombre", "nif", "email")),
    ("Expedientes", "expedientes", Expediente, ("ref", "titulo", "municipio", "estado")),
    ("Encargos", "encargos", Encargo, ("titulo", "cliente")),
    ("Peritaciones", "peritaciones", Peritacion, ("cliente", "elemento")),
    ("Tareas", "tareas", Tarea, ("titulo", "estado")),
    ("Certificaciones", "certificaciones", Certificacion, ("numero", "estado")),
    ("Actas", "actas", Acta, ("tipo", "resumen")),
    ("Ordenes", "ordenes", Orden, ("tipo", "descripcion")),
    ("Licencias", "licencias", Licencia, ("tramite", "organismo")),
    # Hueco EX-13: Honorarios (titulo, estado).
    ("Lecciones", "lecciones", Leccion, ("titulo", "ambito")),
)


def _campos(datos: BaseModel) -> dict:
    return {
        clave: valor
        for clave, valor in datos.model_dump(exclude_unset=True, by_alias=False).items()
        if clave not in CAMPOS_NO_MUTABLES
    }


def validar_peso(item: BaseModel) -> None:
    crudo = item.model_dump(mode="json", by_alias=True, exclude_unset=True)
    peso = len(
        json.dumps(crudo, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )
    if peso > MAX_ITEM_BYTES:
        raise ErrorApi(
            413,
            "ITEM_DEMASIADO_GRANDE",
            f"el registro pesa {round(peso / 1024)} KB; el máximo es 3072 KB",
        )


def _validar_referencias(db: Session, modelo, campos: dict) -> None:
    # ``encargos.cliente`` es texto libre en el legacy y no se valida.
    if modelo is Expediente:
        cliente_id = campos.get("cliente_id")
        if cliente_id is not None and db.get(Cliente, cliente_id) is None:
            raise ErrorApi(404, "CLIENTE_NO_EXISTE")
        # Enlace expediente↔obra (EX-14): RLS oculta el proyecto ajeno, así
        # que un id de otro asiento y uno inexistente responden igual.
        obra_id = campos.get("obra_id")
        if obra_id is not None and db.get(Proyecto, obra_id) is None:
            raise ErrorApi(404, "PROYECTO_NO_EXISTE")
        return

    # Las colecciones de EX-05 y EX-06 exigen un expediente del asiento de la
    # sesión. Un expediente inexistente y uno de otro asiento producen la misma
    # respuesta: RLS ya oculta el ajeno al hacer ``db.get``.
    if modelo in MODELOS_CON_EXPEDIENTE:
        expediente_id = campos.get("expediente_id")
        if expediente_id is not None and db.get(Expediente, expediente_id) is None:
            raise ErrorApi(404, "EXPEDIENTE_NO_EXISTE")


def _sincronizar_estado_hecha(campos: dict, registro=None) -> dict:
    """Deja ``estado`` y ``hecha`` coherentes al escribir una tarea.

    * Si llega ``estado`` (no nulo), manda él: ``hecha := estado == 'hecha'``.
    * Si solo llega ``hecha``, se ajusta ``estado`` para que la lectura
      coincida: ``true`` pasa a ``hecha``; ``false`` quita ``hecha`` y deja
      ``pendiente`` (o conserva un estado en curso, como la lectura legacy
      ``estado || (hecha ? 'hecha' : 'pendiente')``).
    """
    if campos.get("estado") is not None:
        campos["hecha"] = campos["estado"] == "hecha"
        return campos

    if "hecha" in campos and campos["hecha"] is not None:
        hecha = bool(campos["hecha"])
        actual = registro.estado if registro is not None else campos.get("estado")
        campos["estado"] = (
            "hecha" if hecha else ("pendiente" if actual in (None, "hecha") else actual)
        )
        campos["hecha"] = hecha
    return campos


def listar(db: Session, modelo):
    return list(
        db.scalars(select(modelo).order_by(modelo.creado_en, modelo.id))
    )


def crear(
    db: Session,
    modelo,
    asiento_id: uuid.UUID,
    datos: BaseModel,
    usuario: User | None = None,
):
    campos = _campos(datos)
    _validar_referencias(db, modelo, campos)
    if modelo is Tarea:
        campos = _sincronizar_estado_hecha(campos)
    registro = modelo(asiento_id=asiento_id, **campos)
    marcar_creacion(registro, usuario)
    db.add(registro)
    db.commit()
    db.refresh(registro)
    return registro


def actualizar(
    db: Session,
    modelo,
    item_id: uuid.UUID,
    datos: BaseModel,
    usuario: User | None = None,
):
    registro = db.get(modelo, item_id)
    if registro is None:
        raise ErrorApi(404, "ITEM_NO_EXISTE")

    campos = _campos(datos)
    _validar_referencias(db, modelo, campos)
    if modelo is Tarea:
        campos = _sincronizar_estado_hecha(campos, registro)
    for clave, valor in campos.items():
        setattr(registro, clave, valor)
    registro.actualizado_en = utcnow()
    marcar_actualizacion(registro, usuario)
    db.commit()
    db.refresh(registro)
    return registro


def aplicar_leccion_a_tarea(
    db: Session,
    asiento_id: uuid.UUID,
    leccion_id: uuid.UUID,
    usuario: User | None = None,
):
    """Acción «→ Tarea»: dos escrituras atómicas en el servidor.

    Crea la tarea con ``titulo = 'Aplicar lección: ' + titulo[:60]``,
    ``estado: 'pendiente'``, el expediente de la lección y ``notas = detalle``,
    y marca la lección ``aplicada``. Reproduce el contrato del legacy, pero sin
    duplicar la lógica en el cliente. Si la lección apunta a un expediente que
    ya no existe, responde el mismo 404 ``EXPEDIENTE_NO_EXISTE`` que cualquier
    alta y no marca nada.
    """
    leccion = db.get(Leccion, leccion_id)
    if leccion is None:
        raise ErrorApi(404, "ITEM_NO_EXISTE")

    campos = {
        "titulo": "Aplicar lección: " + leccion.titulo[:60],
        "estado": "pendiente",
        "hecha": False,
        "expediente_id": leccion.expediente_id,
        "notas": leccion.detalle,
    }
    _validar_referencias(db, Tarea, campos)

    tarea = Tarea(asiento_id=asiento_id, **campos)
    marcar_creacion(tarea, usuario)
    leccion.aplicada = True
    leccion.actualizado_en = utcnow()
    marcar_actualizacion(leccion, usuario)
    db.add(tarea)
    db.commit()
    db.refresh(tarea)
    db.refresh(leccion)
    return tarea, leccion


def borrar(db: Session, modelo, item_id: uuid.UUID) -> None:
    registro = db.get(modelo, item_id)
    if registro is None:
        raise ErrorApi(404, "ITEM_NO_EXISTE")
    db.delete(registro)
    db.commit()


# ---------------------------------------------------------------------------
# Búsqueda global
# ---------------------------------------------------------------------------


def plegar(valor: object) -> str:
    """Minúsculas y sin diacríticos, como el ``NFD`` + ``\\u0300-\\u036f`` legacy."""
    texto = str("" if valor is None else valor).lower()
    return "".join(
        caracter
        for caracter in unicodedata.normalize("NFD", texto)
        if not unicodedata.combining(caracter)
    )


def _detalle(valores: tuple[object, ...]) -> str:
    return " · ".join(str(valor) for valor in valores if valor not in (None, ""))[:120]


def buscar(db: Session, consulta: str) -> list[dict[str, str]]:
    plegada = plegar(consulta.strip())
    if len(plegada) < 2:
        raise ErrorApi(400, "CONSULTA_CORTA")

    resultados: list[dict[str, str]] = []
    for vista, col, modelo, campos in COLECCIONES_BUSQUEDA:
        filas = db.scalars(select(modelo).order_by(modelo.creado_en, modelo.id))
        for fila in filas:
            valores = tuple(getattr(fila, campo) for campo in campos)
            if plegada not in " ".join(plegar(valor) for valor in valores):
                continue
            primero = valores[0]
            resultados.append(
                {
                    "vista": vista,
                    "col": col,
                    "id": str(fila.id),
                    "titulo": str(primero if primero not in (None, "") else fila.id),
                    "detalle": _detalle(valores[1:]),
                }
            )
            if len(resultados) >= 30:
                return resultados
    return resultados
