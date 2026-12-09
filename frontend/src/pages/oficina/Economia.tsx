import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Calendar,
  FileSignature,
  FileText,
  Gauge,
  Landmark,
  Plus,
  RefreshCw,
  Save,
  Tag,
  Trash2,
  TrendingUp,
  Users,
  Wallet,
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import {
  actualizarPropuesta,
  borrarPropuesta,
  calcularHonorarios,
  crearPropuesta,
  guardarEconomia,
  guardarPoliticaPrecio,
  listarPropuestas,
  obtenerEconomia,
  obtenerPanelPrecio,
  obtenerPoliticaPrecio,
} from "@/api/economia";
import { mensajeError } from "@/api/errores";
import { fechaHoraCorta, idCorto } from "@/lib/fechas";
import type {
  CalculadoEconomia,
  DocumentoEconomia,
  EstadoPropuesta,
  PanelPrecio,
  PropuestaHonorarios,
  RespuestaHonorarios,
} from "@/types/economia";

const SECCIONES = [
  {
    id: "equipo",
    etiqueta: "Equipo",
    grupo: "Plan",
    descripcion: "Personas, coste empresa y coste/hora directo.",
    icono: Users,
  },
  {
    id: "ventas",
    etiqueta: "Ventas",
    grupo: "Plan",
    descripcion: "Pipeline, probabilidad y neto para el estudio.",
    icono: TrendingUp,
  },
  {
    id: "presupuesto",
    etiqueta: "Presupuesto",
    grupo: "Plan",
    descripcion: "Cuenta de resultados y márgenes por grupo.",
    icono: Wallet,
  },
  {
    id: "tesoreria",
    etiqueta: "Tesorería",
    grupo: "Plan",
    descripcion: "Cobros, pagos y meses de caja.",
    icono: Landmark,
  },
  {
    id: "honorarios",
    etiqueta: "Honorarios",
    grupo: "Propuestas",
    descripcion: "Cálculo por fases y propuestas guardadas.",
    icono: FileText,
  },
  {
    id: "propuesta",
    etiqueta: "Propuesta",
    grupo: "Propuestas",
    descripcion: "Redacta las condiciones y revisa el documento.",
    icono: FileSignature,
  },
  {
    id: "cronograma",
    etiqueta: "Cronograma",
    grupo: "Análisis",
    descripcion: "Fases encadenadas y semanas de trabajo.",
    icono: Calendar,
  },
  {
    id: "productividad",
    etiqueta: "Productividad",
    grupo: "Análisis",
    descripcion: "Indicadores derivados del plan.",
    icono: Gauge,
  },
  {
    id: "precio",
    etiqueta: "Precio",
    grupo: "Análisis",
    descripcion: "Política, suelo, mínimo y semáforo.",
    icono: Tag,
  },
] as const;

type Vista = (typeof SECCIONES)[number]["id"];
type Grupo = (typeof SECCIONES)[number]["grupo"];

const GRUPOS: Grupo[] = ["Plan", "Propuestas", "Análisis"];

type ResumenHonorariosLocal = {
  horasTotales: number;
  costeDirecto: number;
  honorarios: number;
  costeEstructural: number;
  beneficioBruto: number;
  costeHoraMedio: number;
  sueloNegociacion: number;
  horasColchon: number;
  avisos: string[];
};

const MESES = [
  "Ene",
  "Feb",
  "Mar",
  "Abr",
  "May",
  "Jun",
  "Jul",
  "Ago",
  "Sep",
  "Oct",
  "Nov",
  "Dic",
];

const ESTADOS: EstadoPropuesta[] = [
  "borrador",
  "presentada",
  "aceptada",
  "rechazada",
];

function eur(valor: number | null | undefined, decimales = 2): string {
  if (valor === null || valor === undefined || !Number.isFinite(valor)) {
    return "—";
  }
  return new Intl.NumberFormat("es-ES", {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
    useGrouping: true,
  }).format(valor);
}

function num(valor: number | null | undefined, decimales = 0): string {
  if (valor === null || valor === undefined || !Number.isFinite(valor)) {
    return "—";
  }
  return new Intl.NumberFormat("es-ES", {
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
    useGrouping: true,
  }).format(valor);
}

function porcentaje(valor: number | null | undefined, decimales = 1): string {
  return valor === null || valor === undefined ? "—" : `${num(valor, decimales)} %`;
}

function Tarjeta({
  etiqueta,
  valor,
  testid,
  tono,
}: {
  etiqueta: string;
  valor: ReactNode;
  testid?: string;
  tono?: "ok" | "aviso" | "peligro";
}) {
  const color =
    tono === "ok"
      ? "text-emerald-700"
      : tono === "aviso"
        ? "text-amber-700"
        : tono === "peligro"
          ? "text-red-700"
          : "text-acento";
  return (
    <div className="panel-card p-4">
      <p className={`text-2xl font-bold ${color}`} data-testid={testid}>
        {valor}
      </p>
      <p className="mt-1 text-[11px] uppercase tracking-wide text-tinta-3">
        {etiqueta}
      </p>
    </div>
  );
}

function EntradaNumero({
  valor,
  onChange,
  etiqueta,
  paso = "any",
  ancho = "w-24",
}: {
  valor: number | null | undefined;
  onChange: (valor: number) => void;
  etiqueta: string;
  paso?: string;
  ancho?: string;
}) {
  return (
    <input
      type="number"
      step={paso}
      value={valor ?? ""}
      aria-label={etiqueta}
      onChange={(evento) => onChange(Number(evento.target.value) || 0)}
      className={`${ancho} rounded border border-slate-300 px-2 py-1 text-sm`}
    />
  );
}

function EntradaTexto({
  valor,
  onChange,
  etiqueta,
  ancho = "w-full",
}: {
  valor: string;
  onChange: (valor: string) => void;
  etiqueta: string;
  ancho?: string;
}) {
  return (
    <input
      type="text"
      value={valor}
      aria-label={etiqueta}
      onChange={(evento) => onChange(evento.target.value)}
      className={`${ancho} rounded border border-slate-300 px-2 py-1 text-sm`}
    />
  );
}

function encabezado(texto: string) {
  return (
    <th className="whitespace-nowrap px-2 py-1 text-left text-xs font-semibold text-slate-500">
      {texto}
    </th>
  );
}

const CELDA = "whitespace-nowrap px-2 py-1 text-sm";

export default function Economia() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const solicitada = searchParams.get("seccion");
  const vista: Vista = SECCIONES.some((seccion) => seccion.id === solicitada)
    ? (solicitada as Vista)
    : "equipo";
  const seccion = SECCIONES.find((opcion) => opcion.id === vista) ?? SECCIONES[0];
  const [docEdit, setDocEdit] = useState<DocumentoEconomia | null>(null);
  const [calculo, setCalculo] = useState<RespuestaHonorarios | null>(null);
  const [estado, setEstado] = useState("");

  const irA = (destino: Vista) => {
    const siguiente = new URLSearchParams(searchParams);
    siguiente.set("seccion", destino);
    setSearchParams(siguiente, { replace: true });
  };

  const consulta = useQuery({
    queryKey: ["economia"],
    queryFn: obtenerEconomia,
    retry: false,
  });
  const politica = useQuery({
    queryKey: ["economia", "politica"],
    queryFn: obtenerPoliticaPrecio,
    retry: false,
    enabled: consulta.isSuccess,
  });
  const propuestas = useQuery({
    queryKey: ["economia", "propuestas"],
    queryFn: listarPropuestas,
    retry: false,
    enabled: consulta.isSuccess,
  });
  const panel = useQuery({
    queryKey: ["economia", "panel"],
    queryFn: obtenerPanelPrecio,
    retry: false,
    enabled: consulta.isSuccess && vista === "precio",
  });

  const doc = docEdit ?? consulta.data?.economia ?? null;

  const guardar = useMutation({
    mutationFn: async () => {
      if (!doc) {
        throw new Error("No hay documento cargado");
      }
      return guardarEconomia(doc);
    },
    onSuccess: (data) => {
      setDocEdit(data.economia);
      setCalculo(null);
      queryClient.setQueryData(["economia"], data);
      setEstado(`Guardado ${new Date().toLocaleTimeString("es-ES")}`);
    },
    onError: (error) => setEstado(`No se pudo guardar: ${mensajeError(error)}`),
  });

  const calcular = useMutation({
    mutationFn: async () => {
      if (!doc) {
        throw new Error("No hay documento cargado");
      }
      return calcularHonorarios({
        porcentajes: doc.honorarios.porcentajes,
        fases: doc.honorarios.fases,
      });
    },
    onSuccess: (data) => setCalculo(data),
  });

  const guardarPropuesta = useMutation({
    mutationFn: async () => {
      if (!doc || !resumen) {
        throw new Error("Sin cálculo de honorarios");
      }
      return crearPropuesta({
        titulo: `Propuesta ${doc.anyo} · ${num(resumen.horasTotales)} h`,
        horas: resumen.horasTotales,
        costeDirecto: resumen.costeDirecto,
        honorarios: resumen.honorarios,
        costeEstructural: resumen.costeEstructural,
        beneficioBruto: resumen.beneficioBruto,
        sueloNegociacion: resumen.sueloNegociacion,
        estado: "borrador",
      });
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["economia", "propuestas"] }),
    onError: (error) => setEstado(`No se pudo guardar la propuesta: ${mensajeError(error)}`),
  });

  const cambiarEstado = useMutation({
    mutationFn: async ({ id, valor }: { id: string; valor: EstadoPropuesta }) =>
      actualizarPropuesta(id, { estado: valor }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["economia", "propuestas"] }),
  });

  const quitarPropuesta = useMutation({
    mutationFn: async (id: string) => borrarPropuesta(id, true),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["economia", "propuestas"] }),
  });

  const calculado = consulta.data?.calculado;
  let resumen: ResumenHonorariosLocal | null = null;
  if (calculo) {
    resumen = {
      horasTotales: calculo.resumen.horasTotales,
      costeDirecto: calculo.resumen.costeDirecto,
      honorarios: calculo.resumen.honorarios,
      costeEstructural: calculo.resumen.costeEstructural,
      beneficioBruto: calculo.resumen.beneficioBruto,
      costeHoraMedio: calculo.resumen.costeHoraMedio,
      sueloNegociacion: calculo.resumen.sueloNegociacion,
      horasColchon: calculo.resumen.horasColchon,
      avisos: calculo.avisos,
    };
  } else if (calculado?.honorarios) {
    const h = calculado.honorarios;
    resumen = {
      horasTotales: h.horasTotales,
      costeDirecto: h.cd,
      honorarios: h.h,
      costeEstructural: h.ceE,
      beneficioBruto: h.bbE,
      costeHoraMedio: h.costeHoraMedio,
      sueloNegociacion: h.suelo,
      horasColchon: h.colchon,
      avisos: h.avisos,
    };
  }

  const editar = (fn: (documento: DocumentoEconomia) => void) => {
    setDocEdit((actual) => {
      const base = actual ?? consulta.data?.economia;
      if (!base) {
        return actual;
      }
      const copia = JSON.parse(JSON.stringify(base)) as DocumentoEconomia;
      fn(copia);
      return copia;
    });
  };

  if (consulta.isError) {
    const estadoHttp = (
      consulta.error as unknown as { response?: { status?: number } } | null
    )?.response?.status;
    if (estadoHttp === 403) {
      return (
        <div
          role="alert"
          className="rounded-lg border border-amber-200 bg-amber-50 p-6 text-amber-900"
        >
          <p className="font-semibold">No tienes acceso a Economía.</p>
          <p className="mt-1 text-sm">
            Solo socio, estudio o gestor pueden consultar el plan y el panel de
            precio porque contienen salarios y costes de personas.
          </p>
        </div>
      );
    }
    return (
      <div
        role="alert"
        className="rounded-lg border border-red-200 bg-red-50 p-6 text-red-900"
      >
        No se pudo cargar Economía: {mensajeError(consulta.error)}
      </div>
    );
  }

  if (consulta.isLoading || !doc) {
    return <p className="text-sm text-slate-500">Cargando Economía…</p>;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-tinta-3">
            Oficina · Economía
          </p>
          <h2 className="mt-1 text-2xl font-bold tracking-tight text-slate-950">
            Economía
          </h2>
          <p className="text-sm text-slate-500">
            Plan económico del asiento · {doc.anyo} ·{" "}
            {consulta.data?.sembrado
              ? "semilla sin guardar"
              : "documento guardado"}
          </p>
          {consulta.data?.meta ? (
            <p className="mt-1 text-xs text-tinta-3">
              Última edición por{" "}
              <b className="font-semibold text-tinta-2">
                {consulta.data.meta.actualizadoPor ?? "—"}
              </b>{" "}
              · {fechaHoraCorta(consulta.data.meta.actualizadoEn)}
              {consulta.data.meta.creadoPor
                ? ` · creado por ${consulta.data.meta.creadoPor}`
                : ""}
            </p>
          ) : null}
        </div>
        <div className="flex items-center gap-3">
          <span className="text-sm text-slate-500">{estado}</span>
          <button
            type="button"
            onClick={() => guardar.mutate()}
            disabled={guardar.isPending}
            className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Save className="h-4 w-4" />
            Guardar plan
          </button>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-[230px_minmax(0,1fr)]">
        <aside className="h-fit rounded-xl border border-borde bg-panel p-2 lg:sticky lg:top-4">
          {GRUPOS.map((grupo) => (
            <div key={grupo} className="mb-2 last:mb-0">
              <p className="px-3 pb-1 pt-2 text-[10px] font-bold uppercase tracking-[0.14em] text-tinta-3">
                {grupo}
              </p>
              <div className="space-y-0.5">
                {SECCIONES.filter((opcion) => opcion.grupo === grupo).map(
                  (opcion) => {
                    const Icono = opcion.icono;
                    const activa = vista === opcion.id;
                    return (
                      <button
                        key={opcion.id}
                        type="button"
                        onClick={() => irA(opcion.id)}
                        aria-current={activa ? "page" : undefined}
                        className={
                          activa
                            ? "flex w-full items-center gap-2 rounded-lg border border-acento/40 bg-acento/10 px-3 py-2 text-left text-sm font-semibold text-acento-osc"
                            : "flex w-full items-center gap-2 rounded-lg border border-transparent px-3 py-2 text-left text-sm text-tinta-2 hover:border-borde hover:bg-panel-2"
                        }
                      >
                        <Icono className="h-4 w-4 shrink-0" aria-hidden="true" />
                        {opcion.etiqueta}
                      </button>
                    );
                  },
                )}
              </div>
            </div>
          ))}
        </aside>

        <section className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-borde bg-panel px-4 py-3">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-acento">
                {seccion.grupo}
              </p>
              <h3 className="mt-0.5 text-lg font-semibold text-tinta">
                {seccion.etiqueta}
              </h3>
              <p className="mt-0.5 text-xs text-tinta-3">
                {seccion.descripcion}
              </p>
            </div>
            <span className="rounded-full bg-panel-2 px-2.5 py-1 text-[11px] font-semibold text-tinta-3">
              {SECCIONES.findIndex((opcion) => opcion.id === vista) + 1} /{" "}
              {SECCIONES.length}
            </span>
          </div>

          {vista === "equipo" && (
            <VistaEquipo
              doc={doc}
              editar={editar}
              calculado={calculado}
              suelo={politica.data?.politicaPrecio?.sueloHora ?? null}
              minimo={politica.data?.politicaPrecio?.minimoHora ?? null}
            />
          )}
          {vista === "ventas" && (
            <VistaVentas doc={doc} editar={editar} calculado={calculado} />
          )}
          {vista === "presupuesto" && (
            <VistaPresupuesto doc={doc} editar={editar} calculado={calculado} />
          )}
          {vista === "tesoreria" && (
            <VistaTesoreria doc={doc} editar={editar} calculado={calculado} />
          )}
          {vista === "honorarios" && (
            <VistaHonorarios
              doc={doc}
              editar={editar}
              calculado={calculado}
              resumen={resumen}
              calcular={() => calcular.mutate()}
              calculando={calcular.isPending}
              errorCalculo={
                calcular.isError ? mensajeError(calcular.error) : null
              }
              guardarPropuesta={() => guardarPropuesta.mutate()}
              propuestas={propuestas.data ?? []}
              cambiarEstado={(id, valor) =>
                cambiarEstado.mutate({ id, valor })
              }
              quitarPropuesta={(id) => {
                if (window.confirm("¿Borrar esta propuesta de honorarios?")) {
                  quitarPropuesta.mutate(id);
                }
              }}
            />
          )}
          {vista === "cronograma" && (
            <VistaCronograma calculado={calculado} />
          )}
          {vista === "productividad" && (
            <VistaProductividad calculado={calculado} />
          )}
          {vista === "propuesta" && (
            <VistaPropuesta doc={doc} editar={editar} calculado={calculado} />
          )}
          {vista === "precio" && (
            <VistaPrecio
              key={politica.data?.politicaPrecio?.t ?? "sin-politica"}
              politica={politica.data?.politicaPrecio ?? null}
              panel={panel.data ?? null}
              cargando={panel.isLoading}
              error={panel.isError ? mensajeError(panel.error) : null}
              recargar={() => panel.refetch()}
              guardar={async (entrada) => {
                await guardarPoliticaPrecio(entrada);
                await Promise.all([politica.refetch(), panel.refetch()]);
              }}
              errorPolitica={
                politica.isError ? mensajeError(politica.error) : null
              }
            />
          )}
        </section>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Equipo y coste/hora
// ---------------------------------------------------------------------------

function VistaEquipo({
  doc,
  editar,
  calculado,
  suelo,
  minimo,
}: {
  doc: DocumentoEconomia;
  editar: (fn: (documento: DocumentoEconomia) => void) => void;
  calculado: CalculadoEconomia | undefined;
  suelo: number | null;
  minimo: number | null;
}) {
  const equipo = calculado?.equipo;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Tarjeta
          etiqueta="Costes directos (⅔ socios + colaboradores)"
          valor={eur(equipo?.costesDirectos, 0)}
          testid="costes-directos"
        />
        <Tarjeta
          etiqueta="Horas directas"
          valor={`${num(equipo?.horasDirectas)} h`}
          testid="horas-directas"
        />
        <Tarjeta
          etiqueta="Coste/hora directo"
          valor={
            equipo?.costeHoraDirecto == null
              ? "—"
              : `${eur(equipo.costeHoraDirecto, 2)}/h`
          }
          testid="coste-hora"
        />
        <Tarjeta
          etiqueta="Suelo de negociación (CE)"
          valor={suelo == null ? "—" : `${eur(suelo, 2)}/h`}
          testid="suelo-hora"
        />
        <Tarjeta
          etiqueta="Mínimo (CE + BB)"
          valor={minimo == null ? "—" : `${eur(minimo, 2)}/h`}
          testid="minimo-hora"
        />
      </div>

      <p className="text-xs text-slate-500">
        Criterio: un tercio de la dedicación de los socios se imputa a la
        dirección general (fuera del coste directo); la Seguridad Social de
        empresa se aplica a los no socios. Las cifras se recalculan en el
        servidor al guardar.
      </p>

      <div className="flex flex-wrap items-end gap-4 rounded-lg border border-slate-200 bg-white p-3">
        <label className="text-sm">
          <span className="mb-1 block text-xs text-slate-500">
            SS empresa (%)
          </span>
          <EntradaNumero
            valor={Math.round(doc.reglas.ssPct * 10000) / 100}
            etiqueta="SS empresa (%)"
            paso="0.01"
            onChange={(valor) =>
              editar((documento) => {
                documento.reglas.ssPct = valor / 100;
              })
            }
          />
        </label>
        <label className="text-sm">
          <span className="mb-1 block text-xs text-slate-500">
            Fracción DG socios (%)
          </span>
          <EntradaNumero
            valor={
              Math.round(doc.reglas.fraccionDGSocios * 100 * 100) / 100
            }
            etiqueta="Fracción DG socios (%)"
            paso="0.01"
            onChange={(valor) =>
              editar((documento) => {
                documento.reglas.fraccionDGSocios = valor / 100;
              })
            }
          />
        </label>
      </div>

      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="min-w-full">
          <thead className="border-b border-slate-200 bg-slate-50">
            <tr>
              {encabezado("Rol / persona")}
              {encabezado("Categoría")}
              {encabezado("Bruto anual")}
              {encabezado("Horas/año")}
              {encabezado("SS empresa")}
              {encabezado("Bonificación")}
              {encabezado("Coste empresa")}
              {encabezado("€/h")}
              {encabezado("")}
            </tr>
          </thead>
          <tbody>
            {doc.equipo.map((fila, indice) => {
              const etiqueta = fila.nombre || fila.rol || `persona ${indice + 1}`;
              const calculada = equipo?.filas[indice];
              return (
                <tr key={fila.id ?? indice} className="border-b border-slate-100">
                  <td className={CELDA}>
                    <EntradaTexto
                      valor={String(fila.nombre ?? fila.rol ?? "")}
                      etiqueta={`rol ${etiqueta}`}
                      ancho="w-44"
                      onChange={(valor) =>
                        editar((documento) => {
                          documento.equipo[indice].nombre = valor;
                        })
                      }
                    />
                  </td>
                  <td className={CELDA}>
                    <select
                      value={fila.categoria}
                      aria-label={`categoría ${etiqueta}`}
                      onChange={(evento) =>
                        editar((documento) => {
                          documento.equipo[indice].categoria = evento.target.value;
                        })
                      }
                      className="rounded border border-slate-300 px-2 py-1 text-sm"
                    >
                      <option value="socio">socio</option>
                      <option value="colaborador">colaborador</option>
                      <option value="admin">admin/DG</option>
                    </select>
                  </td>
                  <td className={CELDA}>
                    <EntradaNumero
                      valor={fila.brutoAnual}
                      etiqueta={`bruto anual ${etiqueta}`}
                      onChange={(valor) =>
                        editar((documento) => {
                          documento.equipo[indice].brutoAnual = valor;
                        })
                      }
                    />
                  </td>
                  <td className={CELDA}>
                    <EntradaNumero
                      valor={fila.horasAnio}
                      etiqueta={`horas anuales ${etiqueta}`}
                      onChange={(valor) =>
                        editar((documento) => {
                          documento.equipo[indice].horasAnio = valor;
                        })
                      }
                    />
                  </td>
                  <td className={CELDA}>{eur(calculada?.ss, 0)}</td>
                  <td className={CELDA}>
                    <EntradaNumero
                      valor={fila.bonificacion}
                      etiqueta={`bonificación ${etiqueta}`}
                      onChange={(valor) =>
                        editar((documento) => {
                          documento.equipo[indice].bonificacion = valor;
                        })
                      }
                    />
                  </td>
                  <td className={CELDA}>{eur(calculada?.coste, 0)}</td>
                  <td className={CELDA}>{num(calculada?.costeHora, 2)}</td>
                  <td className={CELDA}>
                    <button
                      type="button"
                      aria-label={`quitar ${etiqueta}`}
                      onClick={() =>
                        editar((documento) => {
                          documento.equipo.splice(indice, 1);
                        })
                      }
                      className="text-slate-400 hover:text-red-600"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <button
        type="button"
        onClick={() =>
          editar((documento) => {
            documento.equipo.push({
              id: `p${Date.now().toString(36)}`,
              nombre: "",
              categoria: "colaborador",
              brutoAnual: 0,
              bonificacion: 0,
              horasAnio: 1800,
            });
          })
        }
        className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
      >
        <Plus className="h-4 w-4" /> Persona
      </button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Ventas
// ---------------------------------------------------------------------------

function VistaVentas({
  doc,
  editar,
  calculado,
}: {
  doc: DocumentoEconomia;
  editar: (fn: (documento: DocumentoEconomia) => void) => void;
  calculado: CalculadoEconomia | undefined;
}) {
  const ventas = calculado?.ventas;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Tarjeta etiqueta="Ventas previstas" valor={eur(ventas?.total, 0)} testid="ventas-total" />
        <Tarjeta etiqueta="Colaboradores externos" valor={eur(ventas?.gastos, 0)} />
        <Tarjeta etiqueta="Neto para el estudio" valor={eur(ventas?.neto, 0)} testid="ventas-neto" />
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="min-w-full">
          <thead className="border-b border-slate-200 bg-slate-50">
            <tr>
              {encabezado("Línea")}
              {encabezado("Encargo")}
              {encabezado("Contratado")}
              {encabezado("En gestión")}
              {encabezado("% éxito")}
              {encabezado("Ponderado")}
              {encabezado("Colab. estruct.")}
              {encabezado("Colab. instal.")}
              {encabezado("Colab. medic.")}
              {encabezado("Colab. otros")}
              {encabezado("Neto")}
            </tr>
          </thead>
          <tbody>
            {doc.ventas.map((fila, indice) => {
              const calculada = ventas?.filas[indice];
              return (
                <tr key={indice} className="border-b border-slate-100">
                  <td className={CELDA}>{fila.linea}</td>
                  <td className={CELDA}>
                    <EntradaTexto
                      valor={fila.nombre ?? ""}
                      etiqueta={`nombre ${fila.linea}`}
                      ancho="w-36"
                      onChange={(valor) =>
                        editar((documento) => {
                          documento.ventas[indice].nombre = valor;
                        })
                      }
                    />
                  </td>
                  {(
                    [
                      ["contratado", "contratado"],
                      ["enGestion", "en gestión"],
                      ["pctExito", "% éxito"],
                      ["colabEstructuras", "colab. estructuras"],
                      ["colabInstalaciones", "colab. instalaciones"],
                      ["colabMediciones", "colab. mediciones"],
                      ["colabOtros", "colab. otros"],
                    ] as const
                  ).map(([clave, etiqueta]) => (
                    <td key={clave} className={CELDA}>
                      <EntradaNumero
                        valor={Number(fila[clave] ?? 0)}
                        etiqueta={`${etiqueta} ${fila.linea}`}
                        onChange={(valor) =>
                          editar((documento) => {
                            documento.ventas[indice][clave] = valor;
                          })
                        }
                      />
                    </td>
                  ))}
                  <td className={CELDA}>{eur(calculada?.ponderado, 0)}</td>
                  <td className={CELDA}>{eur(calculada?.neto, 0)}</td>
                </tr>
              );
            })}
          </tbody>
          <tfoot>
            <tr className="bg-slate-50 font-semibold">
              <td className={CELDA} colSpan={5}>
                TOTAL
              </td>
              <td className={CELDA}>{eur(ventas?.ponderado, 0)}</td>
              <td className={CELDA} colSpan={4} />
              <td className={CELDA}>{eur(ventas?.neto, 0)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <button
        type="button"
        onClick={() =>
          editar((documento) => {
            documento.ventas.push({
              linea: "Proyectos",
              nombre: "",
              contratado: 0,
              enGestion: 0,
              pctExito: 50,
              colabEstructuras: 0,
              colabInstalaciones: 0,
              colabMediciones: 0,
              colabOtros: 0,
            });
          })
        }
        className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
      >
        <Plus className="h-4 w-4" /> Línea de venta
      </button>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Presupuesto
// ---------------------------------------------------------------------------

function VistaPresupuesto({
  doc,
  editar,
  calculado,
}: {
  doc: DocumentoEconomia;
  editar: (fn: (documento: DocumentoEconomia) => void) => void;
  calculado: CalculadoEconomia | undefined;
}) {
  const presupuesto = calculado?.presupuesto;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Tarjeta etiqueta="A · ingresos netos" valor={eur(presupuesto?.A, 0)} />
        <Tarjeta
          etiqueta="C · margen bruto (A−B)"
          valor={`${eur(presupuesto?.C, 0)} (${porcentaje(presupuesto?.pctC)})`}
        />
        <Tarjeta
          etiqueta="E · margen neto (C−D)"
          valor={`${eur(presupuesto?.E, 0)} (${porcentaje(presupuesto?.pctE)})`}
          testid="margen-neto"
        />
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="min-w-full">
          <thead className="border-b border-slate-200 bg-slate-50">
            <tr>
              {encabezado("Grupo")}
              {encabezado("Cuenta")}
              {encabezado("Concepto")}
              {encabezado("Importe")}
              {encabezado("% s/ ingresos")}
            </tr>
          </thead>
          <tbody>
            {doc.presupuesto.map((cuenta, indice) => (
              <tr key={indice} className="border-b border-slate-100">
                <td className={CELDA}>{cuenta.grupo}</td>
                <td className={CELDA}>{cuenta.cuenta}</td>
                <td className={CELDA}>{cuenta.concepto}</td>
                <td className={CELDA}>
                  <EntradaNumero
                    valor={cuenta.importe}
                    etiqueta={`importe ${cuenta.concepto}`}
                    onChange={(valor) =>
                      editar((documento) => {
                        documento.presupuesto[indice].importe = valor;
                      })
                    }
                  />
                </td>
                <td className={CELDA}>
                  {presupuesto && presupuesto.A
                    ? porcentaje((100 * cuenta.importe) / presupuesto.A)
                    : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Tesorería
// ---------------------------------------------------------------------------

function VistaTesoreria({
  doc,
  editar,
  calculado,
}: {
  doc: DocumentoEconomia;
  editar: (fn: (documento: DocumentoEconomia) => void) => void;
  calculado: CalculadoEconomia | undefined;
}) {
  const tesoreria = calculado?.tesoreria;
  const bloques = [
    ["gastos", "Gastos"],
    ["ingresos", "Ingresos"],
  ] as const;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Tarjeta etiqueta="Ingresos planificados" valor={eur(tesoreria?.totalIngresos, 0)} />
        <Tarjeta etiqueta="Gastos planificados" valor={eur(tesoreria?.totalGastos, 0)} />
        <Tarjeta
          etiqueta={`Meses con caja en rojo · mínimo ${eur(tesoreria?.minimo, 0)}`}
          valor={num(tesoreria?.rojos)}
          tono={(tesoreria?.rojos ?? 0) > 0 ? "peligro" : "ok"}
        />
      </div>
      {bloques.map(([clave, titulo]) => (
        <div key={clave} className="space-y-1">
          <h3 className="text-sm font-semibold text-slate-700">{titulo}</h3>
          <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
            <table className="min-w-full">
              <thead className="border-b border-slate-200 bg-slate-50">
                <tr>
                  {encabezado("Partida")}
                  {MESES.map((mes) => (
                    <th key={mes} className="px-1 py-1 text-xs text-slate-500">
                      {mes}
                    </th>
                  ))}
                  {encabezado("Total")}
                </tr>
              </thead>
              <tbody>
                {doc.tesoreria[clave].map((fila, indice) => (
                  <tr key={indice} className="border-b border-slate-100">
                    <td className={CELDA}>
                      <EntradaTexto
                        valor={fila.nombre}
                        etiqueta={`${titulo} partida ${indice + 1}`}
                        ancho="w-36"
                        onChange={(valor) =>
                          editar((documento) => {
                            documento.tesoreria[clave][indice].nombre = valor;
                          })
                        }
                      />
                    </td>
                    {MESES.map((mes, mesIndice) => (
                      <td key={mes} className="px-1 py-1">
                        <input
                          type="number"
                          step="any"
                          value={fila.meses[mesIndice] ?? 0}
                          aria-label={`${fila.nombre} ${mes}`}
                          onChange={(evento) =>
                            editar((documento) => {
                              documento.tesoreria[clave][indice].meses[mesIndice] =
                                Number(evento.target.value) || 0;
                            })
                          }
                          className="w-20 rounded border border-slate-300 px-1 py-1 text-xs"
                        />
                      </td>
                    ))}
                    <td className={CELDA}>
                      {eur(
                        fila.meses.reduce((total, valor) => total + (valor || 0), 0),
                        0,
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="min-w-full">
          <thead className="border-b border-slate-200 bg-slate-50">
            <tr>
              {encabezado("")}
              {MESES.map((mes) => (
                <th key={mes} className="px-1 py-1 text-xs text-slate-500">
                  {mes}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr className="border-b border-slate-100">
              <td className={CELDA}>Beneficio</td>
              {tesoreria?.meses.map((mes) => (
                <td
                  key={mes.i}
                  className={`px-2 py-1 text-sm ${mes.beneficio < 0 ? "text-red-700" : ""}`}
                >
                  {eur(mes.beneficio, 0)}
                </td>
              ))}
            </tr>
            <tr>
              <td className={CELDA}>Acumulado</td>
              {tesoreria?.meses.map((mes) => (
                <td
                  key={mes.i}
                  className={`px-2 py-1 text-sm font-semibold ${mes.acumulado < 0 ? "text-red-700" : ""}`}
                >
                  {eur(mes.acumulado, 0)}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Honorarios y propuestas
// ---------------------------------------------------------------------------

function VistaHonorarios({
  doc,
  editar,
  calculado,
  resumen,
  calcular,
  calculando,
  errorCalculo,
  guardarPropuesta,
  propuestas,
  cambiarEstado,
  quitarPropuesta,
}: {
  doc: DocumentoEconomia;
  editar: (fn: (documento: DocumentoEconomia) => void) => void;
  calculado: CalculadoEconomia | undefined;
  resumen:
    | {
        horasTotales: number;
        costeDirecto: number;
        honorarios: number;
        costeEstructural: number;
        beneficioBruto: number;
        costeHoraMedio: number;
        sueloNegociacion: number;
        horasColchon: number;
        avisos: string[];
      }
    | null;  calcular: () => void;
  calculando: boolean;
  errorCalculo: string | null;
  guardarPropuesta: () => void;
  propuestas: PropuestaHonorarios[];
  cambiarEstado: (id: string, valor: EstadoPropuesta) => void;
  quitarPropuesta: (id: string) => void;
}) {
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tarjeta
          etiqueta="Honorarios H = CD / (1−CE−BB)"
          valor={eur(resumen?.honorarios, 2)}
          testid="honorarios-total"
        />
        <Tarjeta
          etiqueta={`Coste directo · ${num(resumen?.horasTotales)} h`}
          valor={eur(resumen?.costeDirecto, 2)}
          testid="coste-directo"
        />
        <Tarjeta
          etiqueta="Suelo de negociación (beneficio 0)"
          valor={eur(resumen?.sueloNegociacion, 2)}
          testid="suelo-negociacion"
        />
        <Tarjeta
          etiqueta="Colchón al coste medio"
          valor={`${num(resumen?.horasColchon, 1)} h`}
          testid="horas-colchon"
        />
      </div>

      <div className="flex flex-wrap items-end gap-4 rounded-lg border border-slate-200 bg-white p-3">
        {(
          [
            ["cd", "CD %"],
            ["ce", "CE %"],
            ["bb", "BB %"],
          ] as const
        ).map(([clave, etiqueta]) => (
          <label key={clave} className="text-sm">
            <span className="mb-1 block text-xs text-slate-500">{etiqueta}</span>
            <EntradaNumero
              valor={doc.honorarios.porcentajes[clave]}
              etiqueta={etiqueta}
              onChange={(valor) =>
                editar((documento) => {
                  documento.honorarios.porcentajes[clave] = valor;
                })
              }
            />
          </label>
        ))}
        <button
          type="button"
          onClick={calcular}
          disabled={calculando}
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          {calculando ? "Calculando…" : "Calcular honorarios"}
        </button>
        <button
          type="button"
          onClick={guardarPropuesta}
          className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800"
        >
          Guardar como propuesta
        </button>
      </div>

      {errorCalculo && (
        <p role="alert" className="text-sm text-red-700">
          {errorCalculo}
        </p>
      )}
      {resumen && resumen.avisos.length > 0 && (
        <ul className="list-disc pl-5 text-sm text-amber-800">
          {resumen.avisos.map((aviso) => (
            <li key={aviso}>{aviso}</li>
          ))}
        </ul>
      )}

      {doc.honorarios.fases.map((fase, indiceFase) => {
        const calculada = calculado?.honorarios.fases[indiceFase];
        return (
          <div
            key={indiceFase}
            className="space-y-2 rounded-lg border border-slate-200 bg-white p-3"
          >
            <div className="flex flex-wrap items-center gap-2">
              <EntradaTexto
                valor={fase.nombre}
                etiqueta={`nombre fase ${indiceFase + 1}`}
                ancho="w-64"
                onChange={(valor) =>
                  editar((documento) => {
                    documento.honorarios.fases[indiceFase].nombre = valor;
                  })
                }
              />
              <span className="text-xs text-slate-500">semanas</span>
              <EntradaNumero
                valor={fase.semanas}
                etiqueta={`semanas fase ${indiceFase + 1}`}
                onChange={(valor) =>
                  editar((documento) => {
                    documento.honorarios.fases[indiceFase].semanas = valor;
                  })
                }
              />
              <span className="text-xs text-slate-500">
                {calculada ? `${eur(calculada.coste, 2)} · ${num(calculada.horas)} h` : ""}
              </span>
              <button
                type="button"
                aria-label={`quitar fase ${indiceFase + 1}`}
                onClick={() =>
                  editar((documento) => {
                    documento.honorarios.fases.splice(indiceFase, 1);
                  })
                }
                className="ml-auto text-slate-400 hover:text-red-600"
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="min-w-full">
                <thead>
                  <tr>
                    {encabezado("Rol")}
                    {encabezado("días/sem")}
                    {encabezado("h/día")}
                    {encabezado("€/h")}
                    {encabezado("Horas")}
                    {encabezado("Coste")}
                    {encabezado("")}
                  </tr>
                </thead>
                <tbody>
                  {fase.lineas.map((linea, indiceLinea) => {
                    const lineaCalculada = calculada?.lineas[indiceLinea];
                    return (
                      <tr key={indiceLinea} className="border-t border-slate-100">
                        <td className={CELDA}>
                          <EntradaTexto
                            valor={linea.rol}
                            etiqueta={`rol línea ${indiceFase + 1}-${indiceLinea + 1}`}
                            ancho="w-40"
                            onChange={(valor) =>
                              editar((documento) => {
                                documento.honorarios.fases[indiceFase].lineas[
                                  indiceLinea
                                ].rol = valor;
                              })
                            }
                          />
                        </td>
                        {(
                          [
                            ["diasSemana", "días/semana"],
                            ["horasDia", "horas/día"],
                            ["costeHora", "coste/hora"],
                          ] as const
                        ).map(([clave, etiqueta]) => (
                          <td key={clave} className={CELDA}>
                            <EntradaNumero
                              valor={linea[clave]}
                              etiqueta={`${etiqueta} línea ${indiceFase + 1}-${indiceLinea + 1}`}
                              onChange={(valor) =>
                                editar((documento) => {
                                  documento.honorarios.fases[indiceFase].lineas[
                                    indiceLinea
                                  ][clave] = valor;
                                })
                              }
                            />
                          </td>
                        ))}
                        <td className={CELDA}>{num(lineaCalculada?.horas, 1)}</td>
                        <td className={CELDA}>{eur(lineaCalculada?.coste, 2)}</td>
                        <td className={CELDA}>
                          <button
                            type="button"
                            aria-label={`quitar línea ${indiceFase + 1}-${indiceLinea + 1}`}
                            onClick={() =>
                              editar((documento) => {
                                documento.honorarios.fases[indiceFase].lineas.splice(
                                  indiceLinea,
                                  1,
                                );
                              })
                            }
                            className="text-slate-400 hover:text-red-600"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <button
              type="button"
              onClick={() =>
                editar((documento) => {
                  documento.honorarios.fases[indiceFase].lineas.push({
                    rol: "",
                    diasSemana: 5,
                    horasDia: 8,
                    costeHora: calculado?.equipo.costeHoraDirecto ?? 0,
                  });
                })
              }
              className="inline-flex items-center gap-1 text-xs text-slate-600 hover:text-slate-900"
            >
              <Plus className="h-3 w-3" /> Línea
            </button>
          </div>
        );
      })}

      <button
        type="button"
        onClick={() =>
          editar((documento) => {
            documento.honorarios.fases.push({
              nombre: `Fase ${documento.honorarios.fases.length + 1}`,
              semanas: 1,
              lineas: [],
            });
          })
        }
        className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
      >
        <Plus className="h-4 w-4" /> Fase
      </button>

      <div className="rounded-lg border border-slate-200 bg-white">
        <h3 className="border-b border-slate-200 px-3 py-2 text-sm font-semibold text-slate-700">
          Propuestas guardadas
        </h3>
        {propuestas.length === 0 ? (
          <p className="px-3 py-2 text-sm text-slate-500">Sin propuestas todavía.</p>
        ) : (
          <table className="min-w-full">
            <thead>
              <tr>
                {encabezado("Título")}
                {encabezado("Horas")}
                {encabezado("Coste directo")}
                {encabezado("Honorarios")}
                {encabezado("Estructura")}
                {encabezado("Beneficio")}
                {encabezado("Suelo")}
                {encabezado("Estado")}
                {encabezado("Creado")}
                {encabezado("Creado por")}
                {encabezado("Actualizado")}
                {encabezado("Actualizado por")}
                {encabezado("ID")}
                {encabezado("")}
              </tr>
            </thead>
            <tbody>
              {propuestas.map((propuesta) => (
                <tr key={propuesta.id} className="border-t border-slate-100">
                  <td className={CELDA}>{propuesta.titulo}</td>
                  <td className={CELDA}>{num(propuesta.horas)}</td>
                  <td className={CELDA}>{eur(propuesta.costeDirecto, 2)}</td>
                  <td className={CELDA}>{eur(propuesta.honorarios, 2)}</td>
                  <td className={CELDA}>
                    {eur(propuesta.costeEstructural, 2)}
                  </td>
                  <td className={CELDA}>{eur(propuesta.beneficioBruto, 2)}</td>
                  <td className={CELDA}>{eur(propuesta.sueloNegociacion, 2)}</td>
                  <td className={CELDA}>
                    <select
                      value={propuesta.estado}
                      aria-label={`estado ${propuesta.titulo}`}
                      onChange={(evento) =>
                        cambiarEstado(
                          propuesta.id,
                          evento.target.value as EstadoPropuesta,
                        )
                      }
                      className="rounded border border-slate-300 px-2 py-1 text-sm"
                    >
                      {ESTADOS.map((estado) => (
                        <option key={estado} value={estado}>
                          {estado}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className={CELDA}>
                    <span className="whitespace-nowrap text-xs text-slate-600">
                      {fechaHoraCorta(propuesta.creadoEn)}
                    </span>
                  </td>
                  <td className={CELDA}>{propuesta.creadoPor ?? "—"}</td>
                  <td className={CELDA}>
                    <span className="whitespace-nowrap text-xs text-slate-600">
                      {fechaHoraCorta(propuesta.actualizadoEn)}
                    </span>
                  </td>
                  <td className={CELDA}>
                    {propuesta.actualizadoPor ?? "—"}
                  </td>
                  <td className={CELDA}>
                    <code
                      title={propuesta.id}
                      className="font-mono text-[11px] text-slate-400"
                    >
                      {idCorto(propuesta.id)}
                    </code>
                  </td>
                  <td className={CELDA}>
                    <button
                      type="button"
                      aria-label={`borrar ${propuesta.titulo}`}
                      onClick={() => quitarPropuesta(propuesta.id)}
                      className="text-slate-400 hover:text-red-600"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Cronograma
// ---------------------------------------------------------------------------

function VistaCronograma({ calculado }: { calculado: CalculadoEconomia | undefined }) {
  const cronograma = calculado?.cronograma;
  if (!cronograma || cronograma.filas.length === 0) {
    return (
      <p className="rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-500">
        {cronograma?.aviso ?? "Sin fases planificadas en Honorarios."}
      </p>
    );
  }
  const colores = [
    "bg-sky-500",
    "bg-emerald-500",
    "bg-amber-500",
    "bg-fuchsia-400",
    "bg-orange-400",
    "bg-lime-500",
    "bg-cyan-400",
  ];
  return (
    <div className="space-y-3">
      <p className="text-xs text-slate-500">
        Cronograma derivado de las fases de honorarios, encadenadas desde el 1
        de enero ({cronograma.totalSemanas} semanas ≈ {cronograma.meses} meses).
        Orientativo: los hitos reales dependen del contrato.
      </p>
      <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-4">
        {cronograma.filas.map((fila, indice) => (
          <div key={indice} className="flex items-center gap-3">
            <div className="w-56 truncate text-xs text-slate-700" title={fila.nombre}>
              {fila.nombre}{" "}
              <span className="text-slate-400">({fila.semanas} sem)</span>
            </div>
            <div className="relative h-5 flex-1 rounded bg-slate-100">
              <div
                className={`absolute inset-y-0 rounded ${colores[indice % colores.length]}`}
                style={{
                  left: `${fila.pctInicio}%`,
                  width: `${fila.pctAncho}%`,
                }}
                title={`sem ${fila.semanaInicio}–${fila.semanaFin}`}
              />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Productividad
// ---------------------------------------------------------------------------

function VistaProductividad({ calculado }: { calculado: CalculadoEconomia | undefined }) {
  const kpi = calculado?.kpis;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Tarjeta
          etiqueta={`Horas directas de ${num(kpi?.horasTotales)} totales`}
          valor={`${num(kpi?.horasDirectas)} h`}
        />
        <Tarjeta
          etiqueta="Coste/hora directo"
          valor={kpi?.costeHoraDirecto == null ? "—" : `${eur(kpi.costeHoraDirecto, 2)}/h`}
        />
        <Tarjeta
          etiqueta="Ingreso planificado por hora directa"
          valor={kpi ? eur(kpi.ingresoPorHoraDirecta, 0) : "—"}
        />
        <Tarjeta
          etiqueta="Meses de tesorería en rojo"
          valor={num(kpi?.tesoreriaRojos)}
          tono={(kpi?.tesoreriaRojos ?? 0) > 0 ? "peligro" : "ok"}
        />
        <Tarjeta
          etiqueta="Estructura sobre ingresos (referencia ≤ 40 %)"
          valor={porcentaje(kpi?.estructuraPct)}
          tono={
            kpi?.estructuraPct == null
              ? undefined
              : kpi.estructuraPct <= 40
                ? "ok"
                : "aviso"
          }
        />
        <Tarjeta etiqueta="Margen neto planificado" valor={porcentaje(kpi?.margenPct)} />
        <Tarjeta etiqueta="Ingresos reales del año" valor={eur(kpi?.reales, 0)} />
        <Tarjeta etiqueta="Gastos reales del año" valor={eur(kpi?.gastosReales, 0)} />
      </div>
      <p className="text-xs text-slate-500">
        Todo derivado de tus datos (equipo, presupuesto, tesorería y apuntes).
        La referencia «estructura ≤ 40 %» es declarada; el objetivo real lo fija
        tu plan.
      </p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Propuesta
// ---------------------------------------------------------------------------

function VistaPropuesta({
  doc,
  editar,
  calculado,
}: {
  doc: DocumentoEconomia;
  editar: (fn: (documento: DocumentoEconomia) => void) => void;
  calculado: CalculadoEconomia | undefined;
}) {
  const hon = calculado?.honorarios;
  const [copiado, setCopiado] = useState(false);
  const fasesConCoste = (hon?.fases ?? []).filter((fase) => fase.coste > 0);
  const totalSemanas = fasesConCoste.reduce(
    (total, fase) => total + (fase.semanas ?? 0),
    0,
  );

  const textoPlano = [
    `PROPUESTA DE HONORARIOS · ${doc.anyo}`,
    "",
    "1. Definición de los trabajos: (pendiente de completar)",
    "2. Superficie de actuación: (pendiente)",
    "3. Presupuesto de obra: (pendiente)",
    "4. Honorarios:",
    ...(fasesConCoste.length
      ? fasesConCoste.map(
          (fase) => `   · ${fase.nombre}: ${eur(fase.coste, 2)}`,
        )
      : ["   · (sin fases con coste todavía)"]),
    `   Total: ${eur(hon?.h, 2)} (CD ${eur(hon?.cd, 2)} · estructura ${eur(hon?.ceE, 2)} · beneficio ${eur(hon?.bbE, 2)})`,
    `5. Plazos: ${totalSemanas ? `${totalSemanas} semanas` : "(pendiente)"}`,
    "6. Inclusiones: (pendiente de completar)",
    `7. Exclusiones: ${doc.propuesta.exclusiones}`,
    `8. Forma de pago: ${doc.propuesta.formaPago}`,
    `9. Observaciones: ${doc.propuesta.observaciones}`,
    `10. Validez: ${doc.propuesta.validez}`,
    "11. Jurisdicción: la que las partes acuerden; en su defecto, juzgados del domicilio del cliente.",
  ].join("\n");

  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(textoPlano);
      setCopiado(true);
      window.setTimeout(() => setCopiado(false), 1500);
    } catch {
      // Sin permiso de portapapeles: el texto sigue visible en la vista previa.
    }
  };

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-acento/30 bg-acento/5 p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-acento-osc">
              Documento comercial
            </p>
            <h4 className="mt-1 text-xl font-bold text-tinta">
              Propuesta de honorarios · {doc.anyo}
            </h4>
            <p className="mt-1 max-w-xl text-sm text-tinta-2">
              Redacta las condiciones y revisa el documento final. Los importes
              se recalculan con el plan y las fases de Honorarios.
            </p>
          </div>
          <div className="rounded-lg border border-acento/30 bg-white px-4 py-3 text-right">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-tinta-3">
              Honorarios totales
            </p>
            <p className="text-2xl font-bold text-acento-osc">
              {eur(hon?.h, 2)}
            </p>
            <p className="text-[11px] text-tinta-3">
              {fasesConCoste.length} fase
              {fasesConCoste.length === 1 ? "" : "s"} con coste ·{" "}
              {num(hon?.horasTotales, 1)} h
            </p>
          </div>
        </div>
        <dl className="mt-4 grid gap-2 sm:grid-cols-3">
          {[
            ["Coste directo", eur(hon?.cd, 2)],
            ["Coste estructura", eur(hon?.ceE, 2)],
            ["Beneficio bruto", eur(hon?.bbE, 2)],
          ].map(([etiqueta, valor]) => (
            <div
              key={etiqueta}
              className="rounded-lg border border-borde bg-white px-3 py-2"
            >
              <dt className="text-[10px] uppercase tracking-wide text-tinta-3">
                {etiqueta}
              </dt>
              <dd className="mt-0.5 text-base font-semibold text-tinta">
                {valor}
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
        <div className="space-y-3">
          <section className="panel-card p-4">
            <h4 className="text-sm font-semibold text-tinta">Forma de pago</h4>
            <p className="mt-0.5 text-xs text-tinta-3">
              Describe hitos, porcentajes y plazos de facturación.
            </p>
            <textarea
              value={doc.propuesta.formaPago}
              aria-label="Forma de pago"
              onChange={(evento) =>
                editar((documento) => {
                  documento.propuesta.formaPago = evento.target.value;
                })
              }
              rows={4}
              className="campo-input mt-2"
            />
          </section>

          <div className="grid gap-3 sm:grid-cols-2">
            <section className="panel-card p-4">
              <h4 className="text-sm font-semibold text-tinta">Validez</h4>
              <p className="mt-0.5 text-xs text-tinta-3">
                Periodo durante el que se mantiene la oferta.
              </p>
              <input
                value={doc.propuesta.validez}
                aria-label="Validez"
                onChange={(evento) =>
                  editar((documento) => {
                    documento.propuesta.validez = evento.target.value;
                  })
                }
                className="campo-input mt-2"
              />
            </section>
            <section className="panel-card p-4">
              <h4 className="text-sm font-semibold text-tinta">
                Observaciones
              </h4>
              <p className="mt-0.5 text-xs text-tinta-3">
                Condiciones particulares del encargo.
              </p>
              <textarea
                value={doc.propuesta.observaciones}
                aria-label="Observaciones"
                onChange={(evento) =>
                  editar((documento) => {
                    documento.propuesta.observaciones = evento.target.value;
                  })
                }
                rows={3}
                className="campo-input mt-2"
              />
            </section>
          </div>

          <section className="panel-card border-l-4 border-l-peligro p-4">
            <h4 className="text-sm font-semibold text-tinta">Exclusiones</h4>
            <p className="mt-0.5 text-xs text-tinta-3">
              Lo que no incluye la propuesta. Es la cláusula que evita
              malentendidos: sé explícito.
            </p>
            <textarea
              value={doc.propuesta.exclusiones}
              aria-label="Exclusiones"
              onChange={(evento) =>
                editar((documento) => {
                  documento.propuesta.exclusiones = evento.target.value;
                })
              }
              rows={6}
              className="campo-input mt-2"
            />
          </section>
        </div>

        <section className="panel-card overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-borde bg-panel-2 px-4 py-3">
            <div>
              <h4 className="text-sm font-semibold text-tinta">
                Vista previa
              </h4>
              <p className="text-[11px] text-tinta-3">
                Se actualiza mientras editas. No se guarda hasta pulsar
                «Guardar plan».
              </p>
            </div>
            <button
              type="button"
              onClick={() => void copiar()}
              className="btn btn-mini"
            >
              {copiado ? "Copiado" : "Copiar texto"}
            </button>
          </div>

          <div className="bg-fondo p-4">
            <article className="mx-auto max-w-2xl rounded-lg border border-borde bg-white p-6 shadow-sm">
              <header className="border-b border-borde pb-3">
                <p className="text-[10px] font-bold uppercase tracking-[0.18em] text-acento-osc">
                  Propuesta de honorarios
                </p>
                <h5 className="mt-1 text-xl font-bold text-tinta">
                  {doc.anyo}
                </h5>
                <p className="mt-0.5 text-xs text-tinta-3">
                  Documento económico del estudio
                </p>
              </header>

              <div className="mt-4 space-y-4 text-[13px] leading-5 text-tinta-2">
                <section>
                  <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                    1. Definición de los trabajos
                  </h6>
                  <p className="mt-1 rounded-md bg-panel-2 px-3 py-2 text-tinta-3">
                    Pendiente de completar con el alcance del encargo.
                  </p>
                </section>
                <section className="grid gap-2 sm:grid-cols-2">
                  <div>
                    <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                      2. Superficie de actuación
                    </h6>
                    <p className="mt-1 rounded-md bg-panel-2 px-3 py-2 text-tinta-3">
                      Pendiente
                    </p>
                  </div>
                  <div>
                    <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                      3. Presupuesto de obra
                    </h6>
                    <p className="mt-1 rounded-md bg-panel-2 px-3 py-2 text-tinta-3">
                      Pendiente
                    </p>
                  </div>
                </section>

                <section className="rounded-lg border border-acento/30 bg-acento/5 p-3">
                  <h6 className="text-[11px] font-bold uppercase tracking-wide text-acento-osc">
                    4. Honorarios
                  </h6>
                  <div className="mt-2 flex flex-wrap items-baseline justify-between gap-2">
                    <span className="font-medium text-tinta">Total</span>
                    <b className="text-lg text-acento-osc">
                      {eur(hon?.h, 2)}
                    </b>
                  </div>
                  <dl className="mt-2 grid gap-2 text-xs sm:grid-cols-3">
                    <div>
                      <dt className="text-tinta-3">Coste directo</dt>
                      <dd className="font-semibold text-tinta">{eur(hon?.cd, 2)}</dd>
                    </div>
                    <div>
                      <dt className="text-tinta-3">Estructura</dt>
                      <dd className="font-semibold text-tinta">
                        {eur(hon?.ceE, 2)}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-tinta-3">Beneficio</dt>
                      <dd className="font-semibold text-tinta">
                        {eur(hon?.bbE, 2)}
                      </dd>
                    </div>
                  </dl>
                </section>

                <section>
                  <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                    5. Desglose por fases
                  </h6>
                  {fasesConCoste.length ? (
                    <ul className="mt-1 divide-y divide-borde rounded-md border border-borde">
                      {fasesConCoste.map((fase) => (
                        <li
                          key={fase.nombre}
                          className="flex items-baseline justify-between gap-3 px-3 py-1.5"
                        >
                          <span>
                            {fase.nombre}
                            <span className="ml-2 text-[11px] text-tinta-3">
                              {fase.semanas} sem · {num(fase.horas, 1)} h
                            </span>
                          </span>
                          <b className="text-tinta">{eur(fase.coste, 2)}</b>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-1 rounded-md bg-panel-2 px-3 py-2 text-tinta-3">
                      Sin fases con coste. Completa Honorarios para ver el
                      desglose.
                    </p>
                  )}
                </section>

                <section>
                  <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                    6. Plazos de entrega
                  </h6>
                  <p className="mt-1">
                    {totalSemanas
                      ? `${totalSemanas} semanas de trabajo planificadas, según el desglose por fases.`
                      : "Pendiente de definir por fases."}
                  </p>
                </section>

                <section>
                  <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                    7. Exclusiones
                  </h6>
                  <p className="mt-1 whitespace-pre-wrap">
                    {doc.propuesta.exclusiones || "Pendiente de completar."}
                  </p>
                </section>

                <section className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                      8. Forma de pago
                    </h6>
                    <p className="mt-1 whitespace-pre-wrap">
                      {doc.propuesta.formaPago || "Pendiente de completar."}
                    </p>
                  </div>
                  <div>
                    <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                      9. Observaciones
                    </h6>
                    <p className="mt-1 whitespace-pre-wrap">
                      {doc.propuesta.observaciones || "Sin observaciones."}
                    </p>
                  </div>
                </section>

                <section className="rounded-md border border-borde bg-panel-2 px-3 py-2">
                  <h6 className="text-[11px] font-bold uppercase tracking-wide text-tinta">
                    10. Validez
                  </h6>
                  <p className="mt-1">
                    {doc.propuesta.validez || "Pendiente de completar."}
                  </p>
                  <p className="mt-2 text-[11px] text-tinta-3">
                    11. Jurisdicción: la que las partes acuerden; en su defecto,
                    juzgados del domicilio del cliente.
                  </p>
                </section>
              </div>
            </article>
          </div>
        </section>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Panel de precio y política
// ---------------------------------------------------------------------------

function VistaPrecio({
  politica,
  panel,
  cargando,
  error,
  recargar,
  guardar,
  errorPolitica,
}: {
  politica: {
    metodoCosteHora: {
      ssPct: number;
      fraccionDGSocios: number;
      preset: string | null;
    };
    ce: number;
    bb: number;
    sueloHora: number | null;
    minimoHora: number | null;
    aprobadaPor: string;
  } | null;
  panel: PanelPrecio | null;
  cargando: boolean;
  error: string | null;
  recargar: () => void;
  guardar: (entrada: {
    preset: string | null;
    ssPct: number;
    fraccionDGSocios: number;
    ce: number;
    bb: number;
  }) => Promise<void>;
  errorPolitica: string | null;
}) {
  const [form, setForm] = useState(() => ({
    preset: politica?.metodoCosteHora.preset ?? "",
    ssPct: politica ? politica.metodoCosteHora.ssPct * 100 : 33,
    fraccionDG: politica
      ? politica.metodoCosteHora.fraccionDGSocios * 100
      : (1 / 3) * 100,
    ce: politica?.ce ?? 30,
    bb: politica?.bb ?? 30,
  }));
  const [guardando, setGuardando] = useState(false);
  const [estado, setEstado] = useState("");

  const semaforo = panel?.semaforo;
  const tono =
    semaforo === "verde" ? "ok" : semaforo === "ámbar" ? "aviso" : semaforo === "rojo" ? "peligro" : undefined;

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <h3 className="mb-3 text-sm font-semibold text-slate-700">
          Política de precio
        </h3>
        <div className="flex flex-wrap items-end gap-4">
          <label className="text-sm">
            <span className="mb-1 block text-xs text-slate-500">Preset</span>
            <select
              value={form.preset}
              aria-label="Preset"
              onChange={(evento) =>
                setForm((actual) => ({ ...actual, preset: evento.target.value }))
              }
              className="rounded border border-slate-300 px-2 py-1 text-sm"
            >
              <option value="">—</option>
              <option value="SI2">SI2 (sin DG)</option>
              <option value="estándar">estándar</option>
            </select>
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-xs text-slate-500">SS (%)</span>
            <EntradaNumero
              valor={form.ssPct}
              etiqueta="SS política (%)"
              onChange={(valor) => setForm((actual) => ({ ...actual, ssPct: valor }))}
            />
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-xs text-slate-500">1/3 DG (%)</span>
            <EntradaNumero
              valor={form.fraccionDG}
              etiqueta="Fracción DG política (%)"
              onChange={(valor) =>
                setForm((actual) => ({ ...actual, fraccionDG: valor }))
              }
            />
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-xs text-slate-500">CE (%)</span>
            <EntradaNumero
              valor={form.ce}
              etiqueta="CE política (%)"
              onChange={(valor) => setForm((actual) => ({ ...actual, ce: valor }))}
            />
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-xs text-slate-500">BB (%)</span>
            <EntradaNumero
              valor={form.bb}
              etiqueta="BB política (%)"
              onChange={(valor) => setForm((actual) => ({ ...actual, bb: valor }))}
            />
          </label>
          <button
            type="button"
            disabled={guardando}
            onClick={async () => {
              setGuardando(true);
              setEstado("");
              try {
                await guardar({
                  preset: form.preset || null,
                  ssPct: form.ssPct / 100,
                  fraccionDGSocios: form.fraccionDG / 100,
                  ce: form.ce,
                  bb: form.bb,
                });
                setEstado("Política guardada");
              } catch (fallo) {
                setEstado(`No se pudo guardar: ${mensajeError(fallo)}`);
              } finally {
                setGuardando(false);
              }
            }}
            className="rounded-md bg-slate-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {guardando ? "Guardando…" : "Guardar política"}
          </button>
          <button
            type="button"
            onClick={recargar}
            className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" /> Actualizar panel
          </button>
          <span className="text-xs text-slate-500">{estado}</span>
        </div>
        {politica && (
          <p className="mt-2 text-xs text-slate-500">
            Aprobada por {politica.aprobadaPor} · suelo{" "}
            {eur(politica.sueloHora, 2)}/h · mínimo {eur(politica.minimoHora, 2)}/h
          </p>
        )}
        {errorPolitica && (
          <p role="alert" className="mt-2 text-sm text-red-700">
            {errorPolitica}
          </p>
        )}
      </div>

      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      {cargando && <p className="text-sm text-slate-500">Calculando panel…</p>}

      {panel && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Tarjeta
              etiqueta="Hora cobrada (cobrado / horas directas)"
              valor={panel.horaCobrada == null ? "—" : `${eur(panel.horaCobrada, 2)}/h`}
              testid="hora-cobrada"
            />
            <Tarjeta
              etiqueta="Semáforo frente a mínimo y suelo"
              valor={panel.semaforo ?? "—"}
              tono={tono}
            />
            <Tarjeta
              etiqueta="DSO (días de cobro)"
              valor={panel.dso == null ? "—" : `${num(panel.dso)} días`}
              testid="dso"
            />
            <Tarjeta
              etiqueta="Provisión de impagos (emitidas > 30 días)"
              valor={eur(panel.provisionImpagos, 2)}
              testid="provision"
            />
            <Tarjeta
              etiqueta="Concentración máxima de cartera (12 m)"
              valor={porcentaje(panel.concentracion[0]?.pct)}
              testid="concentracion"
              tono={panel.alertaConcentracion.length > 0 ? "peligro" : "ok"}
            />
            <Tarjeta
              etiqueta="Coste de administración"
              valor={eur(panel.costeAdministracion, 2)}
              testid="coste-administracion"
            />
            <Tarjeta
              etiqueta="Horas de medición"
              valor={`${num(panel.horasMedicion)} min`}
            />
            <Tarjeta
              etiqueta="Coste de licitación (leads y propuestas)"
              valor={`${num(panel.costeLicitacion.length)} partidas`}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <section className="rounded-lg border border-slate-200 bg-white p-3">
              <h3 className="mb-2 text-sm font-semibold text-slate-700">
                Concentración de cartera (12 meses)
              </h3>
              {panel.concentracion.length === 0 ? (
                <p className="text-sm text-slate-500">Sin cobros en el periodo.</p>
              ) : (
                <table className="min-w-full">
                  <thead>
                    <tr>
                      {encabezado("Cliente")}
                      {encabezado("Importe")}
                      {encabezado("%")}
                    </tr>
                  </thead>
                  <tbody>
                    {panel.concentracion.map((fila) => (
                      <tr key={fila.cliente} className="border-t border-slate-100">
                        <td className={CELDA}>{fila.cliente}</td>
                        <td className={CELDA}>{eur(fila.importe, 0)}</td>
                        <td className={CELDA}>{porcentaje(fila.pct)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              {panel.alertaConcentracion.length > 0 && (
                <p className="mt-2 text-xs text-red-700">
                  Alerta: más del 25 % de la facturación depende de{" "}
                  {panel.alertaConcentracion.map((fila) => fila.cliente).join(", ")}.
                </p>
              )}
            </section>

            <section className="rounded-lg border border-slate-200 bg-white p-3">
              <h3 className="mb-2 text-sm font-semibold text-slate-700">
                Cargas por socio / usuario
              </h3>
              <div data-testid="cargas-socio">
                <table className="min-w-full">
                  <thead>
                    <tr>
                      {encabezado("Usuario")}
                      {encabezado("Directas (min)")}
                      {encabezado("Estructurales (min)")}
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(panel.cargasSocio).map(([usuario, cargas]) => (
                      <tr key={usuario} className="border-t border-slate-100">
                        <td className={CELDA}>{usuario}</td>
                        <td className={CELDA}>{num(cargas.directas)}</td>
                        <td className={CELDA}>{num(cargas.estructurales)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          <section className="rounded-lg border border-slate-200 bg-white p-3">
            <h3 className="mb-2 text-sm font-semibold text-slate-700">
              Coste de licitación
            </h3>
            {panel.costeLicitacion.length === 0 ? (
              <p className="text-sm text-slate-500">Sin leads ni propuestas vivas.</p>
            ) : (
              <table className="min-w-full">
                <thead>
                  <tr>
                    {encabezado("Partida")}
                    {encabezado("Horas estimadas")}
                    {encabezado("Coste")}
                    {encabezado("Importe")}
                    {encabezado("¿Compensa?")}
                  </tr>
                </thead>
                <tbody>
                  {panel.costeLicitacion.map((fila, indice) => (
                    <tr key={indice} className="border-t border-slate-100">
                      <td className={CELDA}>{fila.titulo ?? "—"}</td>
                      <td className={CELDA}>{num(fila.horasEstimadas, 1)}</td>
                      <td className={CELDA}>{eur(fila.coste, 0)}</td>
                      <td className={CELDA}>{eur(fila.importe, 0)}</td>
                      <td className={CELDA}>{fila.compensa ? "sí" : "no"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-3">
            <h3 className="mb-2 text-sm font-semibold text-slate-700">
              Plan vs real
            </h3>
            <table className="min-w-full">
              <thead>
                <tr>
                  {encabezado("Partida")}
                  {encabezado("Previsto")}
                  {encabezado("Real")}
                  {encabezado("Desviación")}
                </tr>
              </thead>
              <tbody>
                {panel.planVsReal.map((fila, indice) => (
                  <tr key={indice} className="border-t border-slate-100">
                    <td className={CELDA}>{fila.partida ?? "—"}</td>
                    <td className={CELDA}>{eur(fila.previsto, 0)}</td>
                    <td className={CELDA}>{eur(fila.real, 0)}</td>
                    <td className={CELDA}>{porcentaje(fila.desviacion)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-3">
            <h3 className="mb-2 text-sm font-semibold text-slate-700">
              Previstas vs consumidas
            </h3>
            {Object.keys(panel.previstasVsConsumidas).length === 0 ? (
              <p className="text-sm text-slate-500">
                Sin horas previstas ni consumidas por expediente.
              </p>
            ) : (
              <table className="min-w-full">
                <thead>
                  <tr>
                    {encabezado("Expediente")}
                    {encabezado("Previstas")}
                    {encabezado("Consumidas")}
                    {encabezado("Desviación")}
                    {encabezado("Aviso")}
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(panel.previstasVsConsumidas).map(
                    ([expediente, fila]) => (
                      <tr key={expediente} className="border-t border-slate-100">
                        <td className={CELDA}>{expediente}</td>
                        <td className={CELDA}>{num(fila.previstas, 1)}</td>
                        <td className={CELDA}>{num(fila.consumidas, 1)}</td>
                        <td className={CELDA}>{porcentaje(fila.desviacionPct)}</td>
                        <td className={CELDA}>{fila.aviso ?? "—"}</td>
                      </tr>
                    ),
                  )}
                </tbody>
              </table>
            )}
          </section>

          <p className="text-xs text-slate-400">
            Última foto calculada:{" "}
            {new Date(panel.calculadoEn).toLocaleString("es-ES")}
          </p>
        </>
      )}
    </div>
  );
}
