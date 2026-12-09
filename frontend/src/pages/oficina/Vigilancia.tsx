import { useQuery } from "@tanstack/react-query";
import { Eye, RefreshCw } from "lucide-react";

import {
  esSinPermiso,
  obtenerVigilanciaDiagnostico,
  obtenerVigilanciaFormulario2,
  TEXTO_SIN_PERMISO,
} from "@/api/estudio";
import { mensajeError } from "@/api/errores";
import { estaActiva, fechaHora } from "@/lib/vigilancia";
import type {
  Acceso,
  DiagnosticoVigilancia,
  FormularioVigilancia,
} from "@/types/estudio";

const NOMBRES_SECCIONES: Record<string, string> = {
  empresa: "Datos de la empresa",
  equipo: "Equipo",
  actividades: "Actividades",
  clientes: "Clientes",
  herramientas: "Herramientas",
  gestion: "Gestión",
  contabilidad: "Contabilidad",
  honorarios: "Honorarios",
  estudio: "Contacto y datos oficiales",
  socios: "Socios",
  gastos: "Desglose del gasto",
  expedientes: "Expedientes",
  encargos: "Encargos y concursos",
  precios: "Precios y decisiones",
  actividad: "Dónde va el tiempo",
};

function Progreso({
  completadas,
  total,
}: {
  completadas: number;
  total: number;
}) {
  return (
    <div className="flex items-center gap-2">
      <div className="flex flex-1 gap-1" aria-hidden="true">
        {Array.from({ length: total }, (_, indice) => (
          <span
            key={indice}
            className={
              indice < completadas
                ? "h-1.5 flex-1 rounded-full bg-emerald-500"
                : "h-1.5 flex-1 rounded-full bg-slate-200"
            }
          />
        ))}
      </div>
      <span className="w-10 text-right text-xs text-slate-500">
        {completadas}/{total}
      </span>
    </div>
  );
}

function Activa({ ultimaActividad }: { ultimaActividad: string | null }) {
  if (!estaActiva(ultimaActividad)) {
    return null;
  }
  return (
    <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-800">
      ● ACTIVA ahora
    </span>
  );
}

function Dato({ etiqueta, valor }: { etiqueta: string; valor: unknown }) {
  if (valor === null || valor === undefined || valor === "") {
    return null;
  }
  return (
    <div className="flex gap-3 py-0.5 text-sm">
      <span className="w-40 shrink-0 text-xs text-slate-500">{etiqueta}</span>
      <span className="font-medium text-slate-800">
        {typeof valor === "boolean" ? (valor ? "sí" : "no") : String(valor)}
      </span>
    </div>
  );
}

function ValorRespuesta({ valor }: { valor: unknown }) {
  if (typeof valor === "boolean") {
    return <>{valor ? "✓ sí" : "— no"}</>;
  }
  if (Array.isArray(valor)) {
    return <>{valor.length ? valor.join(" · ") : "—"}</>;
  }
  if (valor && typeof valor === "object") {
    return <>{JSON.stringify(valor)}</>;
  }
  return <>{String(valor ?? "—")}</>;
}

function RespuestasCompletas({
  datos,
}: {
  datos: Record<string, unknown>;
}) {
  return (
    <details className="mt-2">
      <summary className="cursor-pointer text-xs font-medium text-slate-500 hover:text-slate-800">
        Ver respuestas completas
      </summary>
      <div className="mt-2 space-y-3">
        {Object.entries(datos)
          .filter(
            ([clave, contenido]) =>
              !clave.startsWith("_") &&
              typeof contenido === "object" &&
              contenido !== null,
          )
          .map(([seccion, contenido]) => (
            <div key={seccion} className="rounded-md bg-slate-50 p-3">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                {NOMBRES_SECCIONES[seccion] ?? seccion}
              </p>
              <div className="mt-1 space-y-0.5">
                {Object.entries(contenido as Record<string, unknown>)
                  .filter(
                    ([, valor]) =>
                      valor !== null && valor !== undefined && valor !== "",
                  )
                  .map(([campo, valor]) => (
                    <div key={campo} className="flex gap-3 text-xs">
                      <span className="w-40 shrink-0 text-slate-500">
                        {campo.replace(/([A-Z])/g, " $1")}
                      </span>
                      <span className="text-slate-800">
                        <ValorRespuesta valor={valor} />
                      </span>
                    </div>
                  ))}
              </div>
            </div>
          ))}
      </div>
    </details>
  );
}

function TarjetaDiagnostico({ fila }: { fila: DiagnosticoVigilancia }) {
  return (
    <article className="rounded-lg border border-slate-200 bg-white p-5">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-base font-semibold text-slate-950">
            {fila.empresa || fila.codigo}
          </h3>
          <Activa ultimaActividad={fila.ultimaActividad} />
        </div>
        <span className="text-xs text-slate-500">
          {fechaHora(fila.ultimaActividad)}
        </span>
      </header>
      <div className="mt-3">
        <Progreso
          completadas={fila.seccionesCompletadas}
          total={fila.totalSecciones}
        />
      </div>
      <div className="mt-3">
        <Dato etiqueta="Nombre" valor={fila.detalle.nombre} />
        <Dato etiqueta="Personas" valor={fila.detalle.personas} />
        <Dato
          etiqueta="Actividad principal"
          valor={fila.detalle.actividadPrincipal}
        />
        <Dato etiqueta="Facturación anual" valor={fila.detalle.facturacion} />
        <Dato etiqueta="Gasto mensual" valor={fila.detalle.gastoMensual} />
        <Dato
          etiqueta="Método honorarios"
          valor={fila.detalle.metodoHonorarios}
        />
        <Dato etiqueta="CAD/BIM" valor={fila.detalle.herramientas} />
        <Dato etiqueta="Qué le falta" valor={fila.detalle.queFalta} />
        <Dato
          etiqueta="Comentario final"
          valor={fila.detalle.comentarioFinal}
        />
      </div>
      <RespuestasCompletas datos={fila.datosCompletos} />
    </article>
  );
}

function TarjetaFormulario({ fila }: { fila: FormularioVigilancia }) {
  return (
    <article className="rounded-lg border border-slate-200 bg-white p-5">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-base font-semibold text-slate-950">
            {fila.empresa || fila.codigo}
          </h3>
          <Activa ultimaActividad={fila.ultimaActividad} />
        </div>
        <span className="text-xs text-slate-500">
          {fechaHora(fila.ultimaActividad)}
        </span>
      </header>
      <div className="mt-3">
        <Progreso
          completadas={fila.seccionesCompletadas}
          total={fila.totalSecciones}
        />
      </div>
      <div className="mt-3">
        <Dato
          etiqueta="Retribución objetivo/socio"
          valor={fila.retribucionObjetivo}
        />
        <Dato etiqueta="Pendiente de cobro" valor={fila.pendienteCobro} />
        <Dato etiqueta="Hora que vale" valor={fila.valorHora} />
      </div>
    </article>
  );
}

function TablaAccesos({ accesos }: { accesos: Acceso[] }) {
  if (!accesos.length) {
    return (
      <p className="text-sm text-slate-500">
        Todavía no hay intentos de acceso registrados.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
      <table className="min-w-full text-sm">
        <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="px-4 py-2">Cuándo</th>
            <th className="px-4 py-2">Código</th>
            <th className="px-4 py-2">Resultado</th>
            <th className="px-4 py-2">Empresa</th>
            <th className="px-4 py-2">Origen</th>
          </tr>
        </thead>
        <tbody>
          {accesos.map((acceso, indice) => (
            <tr key={`${acceso.t}-${indice}`} className="border-t border-slate-100">
              <td className="px-4 py-2 text-slate-600">{fechaHora(acceso.t)}</td>
              <td className="px-4 py-2 font-mono text-xs text-slate-700">
                {acceso.codigo}
              </td>
              <td className="px-4 py-2">
                {acceso.ok ? (
                  <span className="text-emerald-700">correcto</span>
                ) : (
                  <span className="text-red-700">fallido</span>
                )}
              </td>
              <td className="px-4 py-2 text-slate-600">
                {acceso.empresa ?? "—"}
              </td>
              <td className="px-4 py-2 text-xs text-slate-500">
                {acceso.origen}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Vigilancia: qué empresas están cumplimentando el diagnóstico y el
 * Formulario 2. Se refresca cada 30 s; «activa ahora» si la última actividad
 * es de hace menos de 10 minutos.
 */
export default function Vigilancia() {
  const diagnostico = useQuery({
    queryKey: ["vigilancia", "diagnostico"],
    queryFn: obtenerVigilanciaDiagnostico,
    refetchInterval: 30_000,
    staleTime: 0,
  });
  const formulario2 = useQuery({
    queryKey: ["vigilancia", "formulario2"],
    queryFn: obtenerVigilanciaFormulario2,
    refetchInterval: 30_000,
    staleTime: 0,
  });

  const error = diagnostico.error ?? formulario2.error;
  const refrescar = () => {
    void diagnostico.refetch();
    void formulario2.refetch();
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-slate-500">Oficina</p>
          <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold tracking-tight text-slate-950">
            <Eye className="h-5 w-5 text-slate-400" />
            Vigilancia
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Empresas cumplimentando el diagnóstico y el Formulario 2. Se
            actualiza solo cada 30 segundos.
          </p>
        </div>
        <button
          type="button"
          onClick={refrescar}
          className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-4 w-4" />
          Refrescar
        </button>
      </header>

      {error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {esSinPermiso(error) ? TEXTO_SIN_PERMISO : mensajeError(error)}
        </p>
      ) : null}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold tracking-tight text-slate-950">
          Diagnóstico
        </h2>
        {diagnostico.isLoading ? (
          <p className="text-sm text-slate-500">Cargando...</p>
        ) : diagnostico.data?.diagnosticos.length ? (
          <div className="space-y-3">
            {diagnostico.data.diagnosticos.map((fila) => (
              <TarjetaDiagnostico key={fila.codigo} fila={fila} />
            ))}
          </div>
        ) : (
          <p className="rounded-md border border-slate-200 bg-white p-4 text-sm text-slate-500">
            Ninguna empresa ha empezado todavía el diagnóstico.
          </p>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold tracking-tight text-slate-950">
          Formulario 2
        </h2>
        {formulario2.isLoading ? (
          <p className="text-sm text-slate-500">Cargando...</p>
        ) : formulario2.data?.formularios.length ? (
          <div className="space-y-3">
            {formulario2.data.formularios.map((fila) => (
              <TarjetaFormulario key={fila.codigo} fila={fila} />
            ))}
          </div>
        ) : (
          <p className="rounded-md border border-slate-200 bg-white p-4 text-sm text-slate-500">
            Ninguna empresa ha empezado todavía el Formulario 2.
          </p>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold tracking-tight text-slate-950">
          Últimos accesos al diagnóstico
        </h2>
        <TablaAccesos accesos={diagnostico.data?.accesos ?? []} />
      </section>
    </div>
  );
}
