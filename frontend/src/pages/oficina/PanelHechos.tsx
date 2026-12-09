import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Clock, Euro } from "lucide-react";

import { mensajeError } from "@/api/errores";
import { obtenerHechos } from "@/api/oficina";

const eur = new Intl.NumberFormat("es-ES", {
  style: "currency",
  currency: "EUR",
});

function useHechos() {
  return useQuery({
    queryKey: ["oficina", "hechos"],
    queryFn: obtenerHechos,
    staleTime: 30_000,
  });
}

function Tarjeta({
  etiqueta,
  valor,
  alerta = false,
}: {
  etiqueta: string;
  valor: string | number;
  alerta?: boolean;
}) {
  return (
    <div
      className={
        alerta
          ? "rounded-lg border border-red-200 bg-red-50 px-4 py-3"
          : "panel-card px-4 py-3"
      }
    >
      <p className="text-[11px] font-semibold uppercase tracking-[0.4px] text-tinta-3">
        {etiqueta}
      </p>
      <p
        className={
          alerta
            ? "mt-1 text-[22px] font-bold text-red-700"
            : "mt-1 text-[22px] font-bold text-acento"
        }
      >
        {valor}
      </p>
    </div>
  );
}

/** Hechos de licencias calculados en servidor (>60 días). */
export function PanelHechosLicencias() {
  const hechos = useHechos();

  if (hechos.isLoading) {
    return <p className="text-sm text-slate-500">Calculando trámites...</p>;
  }
  if (hechos.isError || !hechos.data) {
    return (
      <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
        {hechos.error ? mensajeError(hechos.error) : "No hay datos de trámites."}
      </p>
    );
  }

  const { resumen, atascadas } = hechos.data.licencias;
  return (
    <section className="space-y-3" aria-label="Hechos de licencias">
      <div className="grid gap-3 sm:grid-cols-3">
        <Tarjeta etiqueta="Trámites" valor={resumen.total} />
        <Tarjeta etiqueta="En curso" valor={resumen.enCurso} />
        <Tarjeta
          etiqueta="Más de 60 días"
          valor={resumen.atascadas}
          alerta={resumen.atascadas > 0}
        />
      </div>
      {atascadas.length ? (
        <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            Atascados:{" "}
            {atascadas
              .map(
                (tramite) =>
                  `${tramite.tramite ?? "trámite"} (${tramite.diasDesdeSolicitud} días)`,
              )
              .join(" · ")}
          </p>
        </div>
      ) : null}
    </section>
  );
}

/** Hechos de certificaciones: tramos de antigüedad y DSO. */
export function PanelHechosCertificaciones() {
  const hechos = useHechos();

  if (hechos.isLoading) {
    return <p className="text-sm text-slate-500">Calculando cobros...</p>;
  }
  if (hechos.isError || !hechos.data) {
    return (
      <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
        {hechos.error ? mensajeError(hechos.error) : "No hay datos de cobros."}
      </p>
    );
  }

  const { antiguedad, dso, dsoCobradas, numeracionDuplicada } =
    hechos.data.certificaciones;
  return (
    <section className="space-y-3" aria-label="Hechos de certificaciones">
      <div className="grid gap-3 sm:grid-cols-5">
        {(["0-30", "31-60", "61-90", ">90"] as const).map((tramo) => (
          <Tarjeta
            key={tramo}
            etiqueta={`${tramo} días`}
            valor={eur.format(antiguedad[tramo] ?? 0)}
            alerta={tramo === ">90" && (antiguedad[tramo] ?? 0) > 0}
          />
        ))}
        <Tarjeta
          etiqueta={`DSO (${dsoCobradas} cobradas)`}
          valor={dso === null ? "—" : `${dso} días`}
        />
      </div>
      {numeracionDuplicada.length ? (
        <div className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          <Clock className="mt-0.5 h-4 w-4 shrink-0" />
          <p>
            {numeracionDuplicada.length} numeración(es) repetida(s) dentro del
            mismo expediente.
          </p>
        </div>
      ) : null}
      <p className="flex items-center gap-2 text-xs text-slate-500">
        <Euro className="h-3.5 w-3.5" />
        Importes y antigüedad calculados en servidor sobre certificaciones
        emitidas.
      </p>
    </section>
  );
}
