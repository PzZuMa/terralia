import client from "@/api/client";
import type {
  Acta,
  ActaEvaluacion,
  Apunte,
  Certificacion,
  Cliente,
  ConsultaActa,
  Encargo,
  EntradaActa,
  EntradaApunte,
  EntradaCertificacion,
  EntradaCliente,
  EntradaConsulta,
  EntradaEncargo,
  EntradaExpediente,
  EntradaLeccion,
  EntradaLicencia,
  EntradaOrden,
  EntradaPeritacion,
  EntradaTarea,
  Expediente,
  HechosOficina,
  Leccion,
  Licencia,
  Orden,
  Peritacion,
  Pronunciamiento,
  ResultadoLeccionATarea,
  Tarea,
} from "@/types/oficina";

interface RespuestaLista<T> {
  ok: boolean;
  items: T[];
}

interface RespuestaItem<T> {
  ok: boolean;
  item: T;
}

// La cabecera de confirmación NO se añade automáticamente: solo viaja cuando
// la persona ha confirmado el borrado en la interfaz. Sin ella el backend
// responde 428 HUMAN_GATE_CONFIRMACION y no borra nada.
const CONFIRMACION = { "X-Confirmar": "SI" };

export async function listarClientes(): Promise<Cliente[]> {
  const { data } = await client.get<RespuestaLista<Cliente>>("/oficina/clientes");
  return data.items;
}

export async function crearCliente(item: EntradaCliente): Promise<Cliente> {
  const { data } = await client.post<RespuestaItem<Cliente>>("/oficina/clientes", {
    item,
  });
  return data.item;
}

export async function actualizarCliente(
  id: string,
  item: Partial<EntradaCliente>,
): Promise<Cliente> {
  const { data } = await client.put<RespuestaItem<Cliente>>(
    `/oficina/clientes/${id}`,
    { item },
  );
  return data.item;
}

export async function borrarCliente(
  id: string,
  confirmadoPorPersona: boolean,
): Promise<void> {
  await client.delete(`/oficina/clientes/${id}`, {
    headers: confirmadoPorPersona ? CONFIRMACION : undefined,
  });
}

export async function listarExpedientes(): Promise<Expediente[]> {
  const { data } = await client.get<RespuestaLista<Expediente>>(
    "/oficina/expedientes",
  );
  return data.items;
}

export async function crearExpediente(
  item: EntradaExpediente,
): Promise<Expediente> {
  const { data } = await client.post<RespuestaItem<Expediente>>(
    "/oficina/expedientes",
    { item },
  );
  return data.item;
}

export async function actualizarExpediente(
  id: string,
  item: Partial<EntradaExpediente>,
): Promise<Expediente> {
  const { data } = await client.put<RespuestaItem<Expediente>>(
    `/oficina/expedientes/${id}`,
    { item },
  );
  return data.item;
}

export async function borrarExpediente(
  id: string,
  confirmadoPorPersona: boolean,
): Promise<void> {
  await client.delete(`/oficina/expedientes/${id}`, {
    headers: confirmadoPorPersona ? CONFIRMACION : undefined,
  });
}

export async function listarEncargos(): Promise<Encargo[]> {
  const { data } = await client.get<RespuestaLista<Encargo>>("/oficina/encargos");
  return data.items;
}

export async function crearEncargo(item: EntradaEncargo): Promise<Encargo> {
  const { data } = await client.post<RespuestaItem<Encargo>>("/oficina/encargos", {
    item,
  });
  return data.item;
}

export async function actualizarEncargo(
  id: string,
  item: Partial<EntradaEncargo>,
): Promise<Encargo> {
  const { data } = await client.put<RespuestaItem<Encargo>>(
    `/oficina/encargos/${id}`,
    { item },
  );
  return data.item;
}

export async function borrarEncargo(
  id: string,
  confirmadoPorPersona: boolean,
): Promise<void> {
  await client.delete(`/oficina/encargos/${id}`, {
    headers: confirmadoPorPersona ? CONFIRMACION : undefined,
  });
}

// ---------------------------------------------------------------------------
// EX-05 · colecciones de oficina
// ---------------------------------------------------------------------------

async function listarColeccion<T>(coleccion: string): Promise<T[]> {
  const { data } = await client.get<RespuestaLista<T>>(`/oficina/${coleccion}`);
  return data.items;
}

async function crearItem<T>(coleccion: string, item: unknown): Promise<T> {
  const { data } = await client.post<RespuestaItem<T>>(`/oficina/${coleccion}`, {
    item,
  });
  return data.item;
}

async function actualizarItem<T>(
  coleccion: string,
  id: string,
  item: unknown,
): Promise<T> {
  const { data } = await client.put<RespuestaItem<T>>(
    `/oficina/${coleccion}/${id}`,
    { item },
  );
  return data.item;
}

async function borrarItem(
  coleccion: string,
  id: string,
  confirmadoPorPersona: boolean,
): Promise<void> {
  await client.delete(`/oficina/${coleccion}/${id}`, {
    headers: confirmadoPorPersona ? CONFIRMACION : undefined,
  });
}

export const listarOrdenes = () => listarColeccion<Orden>("ordenes");
export const crearOrden = (item: EntradaOrden) => crearItem<Orden>("ordenes", item);
export const actualizarOrden = (id: string, item: Partial<EntradaOrden>) =>
  actualizarItem<Orden>("ordenes", id, item);
export const borrarOrden = (id: string, confirmado: boolean) =>
  borrarItem("ordenes", id, confirmado);

export const listarCertificaciones = () =>
  listarColeccion<Certificacion>("certificaciones");
export const crearCertificacion = (item: EntradaCertificacion) =>
  crearItem<Certificacion>("certificaciones", item);
export const actualizarCertificacion = (
  id: string,
  item: Partial<EntradaCertificacion>,
) => actualizarItem<Certificacion>("certificaciones", id, item);
export const borrarCertificacion = (id: string, confirmado: boolean) =>
  borrarItem("certificaciones", id, confirmado);

export const listarActas = () => listarColeccion<Acta>("actas");
export const crearActa = (item: EntradaActa) => crearItem<Acta>("actas", item);
export const actualizarActa = (id: string, item: Partial<EntradaActa>) =>
  actualizarItem<Acta>("actas", id, item);
export const borrarActa = (id: string, confirmado: boolean) =>
  borrarItem("actas", id, confirmado);

export const listarLicencias = () => listarColeccion<Licencia>("licencias");
export const crearLicencia = (item: EntradaLicencia) =>
  crearItem<Licencia>("licencias", item);
export const actualizarLicencia = (id: string, item: Partial<EntradaLicencia>) =>
  actualizarItem<Licencia>("licencias", id, item);
export const borrarLicencia = (id: string, confirmado: boolean) =>
  borrarItem("licencias", id, confirmado);

// ---------------------------------------------------------------------------
// EX-06 · tareas, lecciones, peritaciones y apuntes
// ---------------------------------------------------------------------------

export const listarTareas = () => listarColeccion<Tarea>("tareas");
export const crearTarea = (item: EntradaTarea) => crearItem<Tarea>("tareas", item);
export const actualizarTarea = (id: string, item: Partial<EntradaTarea>) =>
  actualizarItem<Tarea>("tareas", id, item);
export const borrarTarea = (id: string, confirmado: boolean) =>
  borrarItem("tareas", id, confirmado);

export const listarLecciones = () => listarColeccion<Leccion>("lecciones");
export const crearLeccion = (item: EntradaLeccion) =>
  crearItem<Leccion>("lecciones", item);
export const actualizarLeccion = (id: string, item: Partial<EntradaLeccion>) =>
  actualizarItem<Leccion>("lecciones", id, item);
export const borrarLeccion = (id: string, confirmado: boolean) =>
  borrarItem("lecciones", id, confirmado);

// Acción «→ Tarea»: una sola operación de servidor (crea la tarea y marca la
// lección); el cliente no duplica la lógica del legacy.
export async function aplicarLeccionATarea(
  id: string,
): Promise<ResultadoLeccionATarea> {
  const { data } = await client.post<{
    ok: boolean;
    tarea: Tarea;
    leccion: Leccion;
  }>(`/oficina/lecciones/${id}/tarea`);
  return { tarea: data.tarea, leccion: data.leccion };
}

export const listarPeritaciones = () =>
  listarColeccion<Peritacion>("peritaciones");
export const crearPeritacion = (item: EntradaPeritacion) =>
  crearItem<Peritacion>("peritaciones", item);
export const actualizarPeritacion = (
  id: string,
  item: Partial<EntradaPeritacion>,
) => actualizarItem<Peritacion>("peritaciones", id, item);
export const borrarPeritacion = (id: string, confirmado: boolean) =>
  borrarItem("peritaciones", id, confirmado);

export const listarApuntes = () => listarColeccion<Apunte>("apuntes");
export const crearApunte = (item: EntradaApunte) =>
  crearItem<Apunte>("apuntes", item);
export const actualizarApunte = (id: string, item: Partial<EntradaApunte>) =>
  actualizarItem<Apunte>("apuntes", id, item);
export const borrarApunte = (id: string, confirmado: boolean) =>
  borrarItem("apuntes", id, confirmado);

// Hechos deterministas: >60 días, tramos de antigüedad y DSO vienen calculados
// del servidor. El cliente solo los presenta.
export async function obtenerHechos(): Promise<HechosOficina> {
  const { data } = await client.get<HechosOficina>("/oficina/hechos");
  return data;
}

// ---------------------------------------------------------------------------
// EX-05 · acta de evaluación (sin DELETE)
// ---------------------------------------------------------------------------

export async function obtenerActaEvaluacion(): Promise<ActaEvaluacion> {
  const { data } = await client.get<{ ok: boolean; acta: ActaEvaluacion }>(
    "/acta-evaluacion",
  );
  return data.acta;
}

export async function anadirConsulta(
  item: EntradaConsulta,
): Promise<{ total: number }> {
  const { data } = await client.post<{ ok: boolean; total: number }>(
    "/acta-evaluacion/consulta",
    item,
  );
  return { total: data.total };
}

export async function pronunciar(
  decision: Pronunciamiento["decision"],
): Promise<Pronunciamiento> {
  const { data } = await client.post<{
    ok: boolean;
    pronunciamiento: Pronunciamiento;
  }>("/acta-evaluacion/pronunciamiento", { pronunciamiento: decision });
  return data.pronunciamiento;
}

export type { ConsultaActa };
