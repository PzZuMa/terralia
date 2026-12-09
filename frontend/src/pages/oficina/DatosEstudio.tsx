import { useQuery } from "@tanstack/react-query";
import { FileSearch } from "lucide-react";
import type { ReactNode } from "react";

import {
  esSinPermiso,
  obtenerEstudioDatos,
  TEXTO_SIN_PERMISO,
} from "@/api/estudio";
import { mensajeError } from "@/api/errores";
import { fechaHora } from "@/lib/vigilancia";

const ETIQUETAS: Record<string, string> = {
  empresa: "Empresa",
  equipo: "Equipo",
  contabilidad: "Contabilidad y gastos",
  actividades: "Actividades",
  clientes: "Clientes",
  herramientas: "Herramientas",
  gestion: "Gestión",
  honorarios: "Honorarios",
  retribucion: "Retribución objetivo de socios",
  gasto: "Desglose de gasto",
  cartera: "Cartera de servicios",
  expedientes: "Expedientes (últimos 30)",
  precios: "Precios y decisiones",
};

function humano(clave: string): string {
  const etiqueta = ETIQUETAS[clave];
  if (etiqueta) {
    return etiqueta;
  }
  return clave
    .replace(/([A-Z])/g, " $1")
    .replace(/^./, (letra) => letra.toUpperCase());
}

function valor(valorCrudo: unknown): ReactNode {
  if (valorCrudo === true) {
    return "✓ sí";
  }
  if (valorCrudo === false) {
    return "— no";
  }
  if (Array.isArray(valorCrudo)) {
    return valorCrudo.length ? valorCrudo.join(" · ") : "—";
  }
  if (valorCrudo && typeof valorCrudo === "object") {
    const claves = Object.entries(valorCrudo)
      .filter(([, contenido]) => Boolean(contenido))
      .map(([clave]) => clave);
    return claves.length ? claves.join(" · ") : "—";
  }
  const texto = String(valorCrudo ?? "").trim();
  return texto === "" ? "—" : texto;
}

function Seccion({
  id,
  datos,
  subtitulo,
}: {
  id: string;
  datos: Record<string, unknown>;
  subtitulo?: string;
}) {
  const filas = Object.keys(datos)
    .filter((clave) => !clave.startsWith("_"))
    .map((clave) => (
      <div
        key={clave}
        className="flex gap-3 border-b border-slate-100 py-1.5 last:border-0"
      >
        <span className="min-w-40 text-xs text-slate-500">{humano(clave)}</span>
        <span className="text-sm text-slate-800">{valor(datos[clave])}</span>
      </div>
    ));

  return (
    <details
      open
      className="rounded-lg border border-slate-200 bg-white p-4"
    >
      <summary className="cursor-pointer text-sm font-semibold text-slate-900">
        {humano(id)}
        {subtitulo ? (
          <span className="ml-2 font-normal text-xs text-slate-400">
            — {subtitulo}
          </span>
        ) : null}
      </summary>
      <div className="mt-2">
        {filas.length ? (
          filas
        ) : (
          <p className="text-sm text-slate-400">
            Sin datos registrados en esta sección.
          </p>
        )}
      </div>
    </details>
  );
}

function Secciones({
  datos,
  subtitulo,
}: {
  datos: Record<string, unknown>;
  subtitulo?: string;
}) {
  const secciones = Object.keys(datos).filter(
    (clave) => !clave.startsWith("_") && typeof datos[clave] === "object",
  );
  if (!secciones.length) {
    return (
      <p className="rounded-md border border-slate-200 bg-white p-4 text-sm text-slate-500">
        Sin datos registrados.
      </p>
    );
  }
  return (
    <div className="space-y-3">
      {secciones.map((seccion) => (
        <Seccion
          key={seccion}
          id={seccion}
          datos={datos[seccion] as Record<string, unknown>}
          subtitulo={subtitulo}
        />
      ))}
    </div>
  );
}

/**
 * Datos del estudio: solo lectura de las respuestas de los formularios.
 *
 * Muestra las rondas archivadas del diagnóstico, la ronda vigente y el
 * Formulario 2. No se portan los cálculos económicos de `datos-estudio.js`
 * (EX-13): aquí no se calcula nada.
 */
export default function DatosEstudio() {
  const consulta = useQuery({
    queryKey: ["estudio-datos"],
    queryFn: obtenerEstudioDatos,
    staleTime: 0,
    refetchOnMount: "always",
  });

  const datos = consulta.data;
  const error = consulta.error;

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-medium text-slate-500">Oficina</p>
        <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold tracking-tight text-slate-950">
          <FileSearch className="h-5 w-5 text-slate-400" />
          Datos del estudio · formularios
        </h1>
        <p className="mt-1 max-w-3xl text-sm text-slate-500">
          Todo lo que el estudio ha entregado vía diagnóstico y Formulario 2,
          tal cual se recogió. Solo lectura; sin cálculos económicos (EX-13).
        </p>
      </header>

      {error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {esSinPermiso(error) ? TEXTO_SIN_PERMISO : mensajeError(error)}
        </p>
      ) : null}

      {consulta.isLoading ? (
        <p className="text-sm text-slate-500">Cargando...</p>
      ) : null}

      {datos ? (
        <div className="space-y-8">
          <section className="space-y-3">
            <h2 className="text-lg font-semibold tracking-tight text-slate-950">
              Diagnóstico
            </h2>
            {datos.diagnostico.archivo.length ? (
              datos.diagnostico.archivo.map((ronda) => (
                <div key={`${ronda.ronda}-${ronda.actualizadoEn}`} className="space-y-2">
                  <p className="text-sm font-medium text-slate-600">
                    Ronda {ronda.ronda} · {fechaHora(ronda.actualizadoEn)}
                  </p>
                  <Secciones datos={ronda.datos} subtitulo={`ronda ${ronda.ronda}`} />
                </div>
              ))
            ) : (
              <p className="rounded-md border border-slate-200 bg-white p-4 text-sm text-slate-500">
                Sin diagnóstico archivado.
              </p>
            )}

            <div className="space-y-2">
              <p className="text-sm font-medium text-slate-600">
                Ronda vigente
              </p>
              {datos.diagnostico.actual ? (
                <Secciones datos={datos.diagnostico.actual} />
              ) : (
                <p className="rounded-md border border-slate-200 bg-white p-4 text-sm text-slate-500">
                  Sin ronda vigente.
                </p>
              )}
            </div>
          </section>

          <section className="space-y-3">
            <h2 className="text-lg font-semibold tracking-tight text-slate-950">
              Formulario 2
            </h2>
            {datos.formulario2 ? (
              <Secciones datos={datos.formulario2} />
            ) : (
              <p className="rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
                Pendiente: el estudio aún no ha completado ninguna sección del
                Formulario 2.
              </p>
            )}
          </section>
        </div>
      ) : null}
    </div>
  );
}
