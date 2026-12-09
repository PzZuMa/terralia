import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, ChevronRight, Loader2, Sparkles, X } from "lucide-react";

import {
  crearActa,
  crearEncargo,
  crearExpediente,
  crearLeccion,
  crearLicencia,
  crearOrden,
  crearTarea,
  listarClientes,
  listarEncargos,
  listarExpedientes,
  listarPeritaciones,
} from "@/api/oficina";
import { listarPropuestas } from "@/api/economia";
import { ejecutarSkill, listarSkills, mensajeIAError } from "@/api/ia";
import { abrirProyecto, guardarProyecto } from "@/api/mesa";
import type { PropuestaHonorarios } from "@/types/economia";
import type { PropuestaIA, ResultadoSkill, SkillPublica } from "@/types/ia";
import type { Cliente, Encargo, Expediente, Peritacion } from "@/types/oficina";
import type { Medicion } from "@/types/mesa";

interface OpcionRegistro {
  id: string;
  etiqueta: string;
}

interface Props {
  vista: string;
  proyectoId?: string | null;
  onAplicado?: (col: string) => void;
}

const CREADO: Record<string, string> = {
  tareas: "Tarea creada.",
  expedientes: "Expediente creado.",
  actas: "Acta creada.",
  ordenes: "Orden creada.",
  lecciones: "Lección creada.",
  licencias: "Trámite creado.",
  encargos: "Encargo creado.",
  "partidas-capitulo": "Capítulos aplicados.",
};

const NOMBRE_REF: Record<string, string> = {
  expedientes: "Expediente",
  clientes: "Cliente",
  peritaciones: "Peritación",
  honorarios: "Propuesta",
  encargos: "Encargo",
};

async function cargarOpciones(coleccion: string): Promise<OpcionRegistro[]> {
  if (coleccion === "expedientes") {
    const filas: Expediente[] = await listarExpedientes();
    return filas.map((fila) => ({
      id: fila.id,
      etiqueta: `${fila.ref || "—"} · ${fila.titulo || ""}`,
    }));
  }
  if (coleccion === "clientes") {
    const filas: Cliente[] = await listarClientes();
    return filas.map((fila) => ({ id: fila.id, etiqueta: fila.nombre }));
  }
  if (coleccion === "peritaciones") {
    const filas: Peritacion[] = await listarPeritaciones();
    return filas.map((fila) => ({
      id: fila.id,
      etiqueta: `${fila.fecha} · ${fila.tipo || "peritación"} · ${fila.cliente || ""}`,
    }));
  }
  if (coleccion === "honorarios") {
    const filas: PropuestaHonorarios[] = await listarPropuestas();
    return filas.map((fila) => ({ id: fila.id, etiqueta: fila.titulo }));
  }
  if (coleccion === "encargos") {
    const filas: Encargo[] = await listarEncargos();
    return filas.map((fila) => ({ id: fila.id, etiqueta: fila.titulo }));
  }
  return [];
}

function sinOrigen(item: PropuestaIA): Record<string, unknown> {
  const limpio: Record<string, unknown> = {};
  for (const [clave, valor] of Object.entries(item)) {
    if (clave === "origen") {
      continue;
    }
    limpio[clave] = valor;
  }
  return limpio;
}

function describirValor(valor: unknown): string {
  if (Array.isArray(valor)) {
    return valor.join(" · ");
  }
  if (valor === null || valor === undefined) {
    return "—";
  }
  if (typeof valor === "object") {
    return JSON.stringify(valor);
  }
  return String(valor);
}

export function CopilotoPanel({ vista, proyectoId, onAplicado }: Props) {
  const queryClient = useQueryClient();
  const [skillId, setSkillId] = useState<string | null>(null);
  const [refId, setRefId] = useState("");
  const [entrada, setEntrada] = useState("");
  const [resultado, setResultado] = useState<ResultadoSkill | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const [aplicando, setAplicando] = useState<number | null>(null);

  const catalogoQuery = useQuery({
    queryKey: ["ia", "skills", vista],
    queryFn: () => listarSkills(vista),
    retry: false,
  });

  const skills: SkillPublica[] = useMemo(
    () => catalogoQuery.data?.skills[vista] ?? [],
    [catalogoQuery.data, vista],
  );
  const skill =
    skills.find((candidata) => candidata.id === skillId) ?? skills[0] ?? null;

  const refQuery = useQuery({
    queryKey: ["ia", "ref", skill?.ref],
    queryFn: () => cargarOpciones(skill?.ref ?? ""),
    enabled: Boolean(skill?.ref),
  });
  const opcionesRef = refQuery.data ?? [];

  const ejecutar = async () => {
    if (!skill) {
      return;
    }
    setError(null);
    setAviso(null);
    if (skill.entrada?.req && entrada.trim().length < 3) {
      setError(`Completa «${skill.entrada.etiqueta}».`);
      return;
    }
    if (skill.refObligatoria && !refId) {
      setError("Elige un registro.");
      return;
    }
    setCargando(true);
    try {
      const respuesta = await ejecutarSkill({
        vista,
        skill: skill.id,
        ...(entrada.trim() ? { entrada: entrada.trim() } : {}),
        ...(refId ? { refId } : {}),
        ...(proyectoId ? { proyectoId } : {}),
      });
      setResultado(respuesta);
    } catch (fallo) {
      setError(mensajeIAError(fallo));
    } finally {
      setCargando(false);
    }
  };

  const quitarPropuesta = (indice: number) => {
    setResultado((actual) =>
      actual
        ? {
            ...actual,
            propuesta: actual.propuesta.filter((_, posicion) => posicion !== indice),
          }
        : actual,
    );
  };

  const aplicarCapitulos = async (item: PropuestaIA) => {
    if (!proyectoId) {
      throw new Error("PROYECTO_REQUERIDO");
    }
    const proyecto = await abrirProyecto(proyectoId);
    const destino = String(item.id);
    const capitulo = String(item.capitulo ?? "");
    const items: Medicion[] = proyecto.items.map((medicion) =>
      medicion.id === destino ? { ...medicion, capitulo } : medicion,
    );
    await guardarProyecto(proyectoId, {
      nombre: proyecto.nombre,
      escala: proyecto.escala,
      sistema: proyecto.sistema,
      pagina: proyecto.pagina,
      zona: proyecto.zona,
      comprobaciones: proyecto.comprobaciones,
      conversacion: proyecto.conversacion,
      coordinaciones: proyecto.coordinaciones,
      items,
    });
    await queryClient.invalidateQueries({
      queryKey: ["mesa", "proyecto", proyectoId],
    });
    await queryClient.invalidateQueries({ queryKey: ["mesa", "proyectos"] });
  };

  const aplicar = async (item: PropuestaIA, indice: number) => {
    if (!resultado) {
      return;
    }
    const col = resultado.col ?? "";
    setError(null);
    setAplicando(indice);
    try {
      if (col === "partidas-capitulo") {
        await aplicarCapitulos(item);
      } else {
        const limpio = sinOrigen(item);
        if (col === "tareas") {
          await crearTarea(limpio as never);
        } else if (col === "expedientes") {
          await crearExpediente(limpio as never);
        } else if (col === "actas") {
          await crearActa(limpio as never);
        } else if (col === "ordenes") {
          await crearOrden(limpio as never);
        } else if (col === "lecciones") {
          await crearLeccion(limpio as never);
        } else if (col === "licencias") {
          await crearLicencia(limpio as never);
        } else if (col === "encargos") {
          await crearEncargo(limpio as never);
        } else {
          throw new Error("Esta propuesta no se puede aplicar desde aquí.");
        }
        await queryClient.invalidateQueries({ queryKey: ["oficina", col] });
        await queryClient.invalidateQueries({ queryKey: ["oficina", "hechos"] });
      }
      quitarPropuesta(indice);
      setAviso(CREADO[col] ?? "Registro creado.");
      onAplicado?.(col);
    } catch (fallo) {
      setError(
        fallo instanceof Error && fallo.message === "PROYECTO_REQUERIDO"
          ? "Abre un proyecto de la mesa para aplicar capítulos."
          : mensajeIAError(fallo),
      );
    } finally {
      setAplicando(null);
    }
  };

  const descartar = (indice: number) => {
    quitarPropuesta(indice);
    setAviso("Propuesta descartada. No se ha guardado nada.");
  };

  if (catalogoQuery.isLoading) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-500">
        <Loader2 className="h-4 w-4 animate-spin" />
        Cargando catálogo…
      </div>
    );
  }

  if (catalogoQuery.isError) {
    return (
      <div
        role="alert"
        data-testid="copiloto-error"
        className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800"
      >
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
        <span>{mensajeIAError(catalogoQuery.error)}</span>
      </div>
    );
  }

  return (
    <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-indigo-600" />
          <h2 className="text-sm font-semibold text-slate-950">Copiloto IA</h2>
        </div>
        <span
          data-testid="copiloto-estado"
          className={
            catalogoQuery.data?.llm
              ? "rounded-full bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700"
              : "rounded-full bg-amber-50 px-2 py-1 text-xs font-medium text-amber-700"
          }
        >
          {catalogoQuery.data?.llm
            ? `IA activa · ${catalogoQuery.data.modelo ?? ""}`
            : "solo hechos calculados (sin LLM)"}
        </span>
      </header>

      <div className="flex flex-wrap gap-2">
        {skills.map((candidata) => (
          <button
            key={candidata.id}
            type="button"
            onClick={() => {
              setSkillId(candidata.id);
              setRefId("");
              setEntrada("");
              setResultado(null);
              setError(null);
              setAviso(null);
            }}
            className={
              candidata.id === skill?.id
                ? "rounded-full border border-indigo-300 bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-800"
                : "rounded-full border border-slate-200 px-3 py-1 text-xs font-medium text-slate-600 hover:bg-slate-50"
            }
          >
            {candidata.nombre}
          </button>
        ))}
      </div>

      {skill ? (
        <>
          <p className="text-sm text-slate-600">{skill.desc}</p>

          <div className="grid gap-3 md:grid-cols-2">
            {skill.ref ? (
              <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
                <span>
                  {NOMBRE_REF[skill.ref] ?? skill.ref}
                  {skill.refObligatoria ? " *" : " (opcional)"}
                </span>
                <select
                  aria-label="Registro"
                  value={refId}
                  onChange={(evento) => setRefId(evento.target.value)}
                  className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="">
                    {skill.refObligatoria ? "— elige —" : "— todos —"}
                  </option>
                  {opcionesRef.map((opcion) => (
                    <option key={opcion.id} value={opcion.id}>
                      {opcion.etiqueta}
                    </option>
                  ))}
                </select>
                {!refQuery.isLoading && opcionesRef.length === 0 ? (
                  <span className="text-amber-700">
                    No hay registros en «{skill.ref}» todavía.
                  </span>
                ) : null}
              </label>
            ) : null}

            {skill.entrada ? (
              <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 md:col-span-2">
                <span>
                  {skill.entrada.etiqueta}
                  {skill.entrada.req ? " *" : ""}
                </span>
                <textarea
                  aria-label={skill.entrada.etiqueta}
                  rows={3}
                  value={entrada}
                  placeholder={skill.entrada.ph ?? undefined}
                  onChange={(evento) => setEntrada(evento.target.value)}
                  className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </label>
            ) : null}
          </div>

          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={ejecutar}
              disabled={cargando}
              className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {cargando ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <ChevronRight className="h-4 w-4" />
              )}
              {cargando ? "Trabajando…" : "Ejecutar"}
            </button>
            {resultado ? (
              <span className="text-xs text-slate-500">
                {resultado.llm
                  ? `Borrador de ${resultado.modelo ?? "la IA"}; revísalo antes de usarlo.`
                  : "Sin LLM: solo cálculos deterministas."}
              </span>
            ) : null}
          </div>
        </>
      ) : (
        <p className="text-sm text-slate-500">
          No hay skills para esta vista.
        </p>
      )}

      {error ? (
        <div
          role="alert"
          data-testid="copiloto-error"
          className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      ) : null}

      {aviso ? (
        <p
          role="status"
          data-testid="copiloto-toast"
          className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700"
        >
          {aviso}
        </p>
      ) : null}

      {resultado ? (
        <div className="space-y-4 border-t border-slate-100 pt-4">
          {resultado.hechos.length ? (
            <div data-testid="copiloto-hechos">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Hechos calculados
              </h3>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
                {resultado.hechos.map((hecho, indice) => (
                  <li key={`${indice}-${hecho.slice(0, 24)}`}>{hecho}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {resultado.aviso ? (
            <p
              data-testid="copiloto-aviso"
              className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900"
            >
              {resultado.aviso}
            </p>
          ) : null}

          {resultado.texto ? (
            <div
              data-testid="copiloto-texto"
              className="whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm leading-6 text-slate-800"
            >
              {resultado.texto}
            </div>
          ) : null}

          {resultado.propuesta.length ? (
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Propuestas ({resultado.propuesta.length}) — revisa y aplica las
                que quieras
              </h3>
              <ul className="mt-2 space-y-2">
                {resultado.propuesta.map((item, indice) => (
                  <li
                    key={`${indice}-${describirValor(
                      item.titulo ?? item.id ?? "",
                    ).slice(0, 32)}`}
                    className="flex flex-col gap-2 rounded-lg border border-slate-200 p-3 md:flex-row md:items-start md:justify-between"
                  >
                    <dl className="grid flex-1 gap-1 text-sm text-slate-700 md:grid-cols-2">
                      {Object.entries(item)
                        .filter(
                          ([clave]) =>
                            clave !== "origen" && clave !== "expedienteId",
                        )
                        .map(([clave, valor]) => (
                          <div key={clave} className="flex gap-2">
                            <dt className="shrink-0 text-xs font-semibold uppercase tracking-wide text-slate-400">
                              {clave}
                            </dt>
                            <dd className="break-words">
                              {describirValor(valor)}
                            </dd>
                          </div>
                        ))}
                    </dl>
                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        type="button"
                        onClick={() => aplicar(item, indice)}
                        disabled={aplicando !== null}
                        className="rounded-md bg-emerald-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
                      >
                        {aplicando === indice ? "Aplicando…" : "Aplicar"}
                      </button>
                      <button
                        type="button"
                        onClick={() => descartar(indice)}
                        disabled={aplicando !== null}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-60"
                      >
                        <X className="h-3 w-3" />
                        Descartar
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ) : resultado.salida === "propuesta" && resultado.llm ? (
            <p className="text-sm text-slate-500">
              El modelo no devolvió propuestas válidas
              {resultado.descartados
                ? ` (${resultado.descartados} descartadas por no cumplir el esquema)`
                : ""}
              .
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
