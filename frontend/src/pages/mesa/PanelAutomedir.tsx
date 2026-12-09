import { ScanLine } from "lucide-react";
import { useEffect, useState } from "react";

import { automedir, estadoAutomedir, mensajeAutomedirError } from "@/api/ia";
import type { ElementoAutomedir, EstadoAutomedir, ResultadoAutomedir } from "@/types/ia";

interface PanelAutomedirProps {
  proyectoId: string | null;
  tipoPlano: string | null;
  onAplicar: (elementos: ElementoAutomedir[]) => Promise<void>;
}

interface Pendiente {
  id: number;
  elemento: ElementoAutomedir;
}

const ETIQUETA_TIPO: Record<ElementoAutomedir["tipo"], string> = {
  area: "área",
  longitud: "longitud",
  recuento: "recuento",
};

const PLANO_NO_RASTER: Record<string, string> = {
  "application/pdf": "PDF",
  "application/dxf": "DXF",
};

/**
 * Automedición por visión con disparo explícito.
 *
 * El cliente **no** captura ni envía la imagen: solo manda `{proyectoId,
 * buscar?}` y el servidor lee el plano de `PLANOS_DIR`. Los elementos son
 * propuestas; «Aplicar» usa el PUT existente de la mesa y «Descartar» no guarda
 * nada. Sin visión configurada, el panel lo dice y el resto de la mesa sigue.
 */
export function PanelAutomedir({
  proyectoId,
  tipoPlano,
  onAplicar,
}: PanelAutomedirProps) {
  const [estado, setEstado] = useState<EstadoAutomedir | null>(null);
  const [estadoError, setEstadoError] = useState(false);
  const [buscar, setBuscar] = useState("");
  const [resultado, setResultado] = useState<ResultadoAutomedir | null>(null);
  const [pendientes, setPendientes] = useState<Pendiente[]>([]);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [ejecutando, setEjecutando] = useState(false);
  const [aplicando, setAplicando] = useState(false);

  useEffect(() => {
    let cancelado = false;
    estadoAutomedir()
      .then((datos) => {
        if (!cancelado) {
          setEstado(datos);
          setEstadoError(false);
        }
      })
      .catch(() => {
        if (!cancelado) {
          setEstado(null);
          setEstadoError(true);
        }
      });
    return () => {
      cancelado = true;
    };
  }, []);

  const estadoTexto = estadoError
    ? "Visión no comprobada — la mesa sigue en manual"
    : estado === null
      ? "Comprobando visión…"
      : estado.configurada
        ? `Visión configurada (${estado.proveedor} · ${estado.modelo})`
        : "Visión no configurada — la mesa sigue en manual";

  const avisoPlano = tipoPlano ? PLANO_NO_RASTER[tipoPlano] : undefined;

  const ejecutar = async () => {
    if (!proyectoId) {
      setMensaje("Abre un proyecto de la mesa para automedir su plano.");
      return;
    }
    setEjecutando(true);
    setMensaje(null);
    setResultado(null);
    setPendientes([]);
    try {
      const datos = await automedir(proyectoId, buscar.trim() || undefined);
      setResultado(datos);
      setPendientes(
        datos.elementos.map((elemento, indice) => ({ id: indice, elemento })),
      );
      if (datos.elementos.length === 0 && datos.aviso) {
        setMensaje(datos.aviso);
      }
    } catch (fallo) {
      setMensaje(mensajeAutomedirError(fallo));
    } finally {
      setEjecutando(false);
    }
  };

  const aplicar = async (indice: number) => {
    const pendiente = pendientes[indice];
    if (!pendiente) {
      return;
    }
    setAplicando(true);
    setMensaje(null);
    try {
      await onAplicar([pendiente.elemento]);
      setPendientes((actual) => actual.filter((_, posicion) => posicion !== indice));
      setMensaje(
        `Aplicada «${pendiente.elemento.etiqueta}»: medición guardada con origen IA.`,
      );
    } catch (fallo) {
      setMensaje(
        fallo instanceof Error
          ? fallo.message
          : "No se pudo guardar la medición propuesta.",
      );
    } finally {
      setAplicando(false);
    }
  };

  const descartar = (indice: number) => {
    const pendiente = pendientes[indice];
    if (!pendiente) {
      return;
    }
    setPendientes((actual) => actual.filter((_, posicion) => posicion !== indice));
    setMensaje(`Descartado «${pendiente.elemento.etiqueta}»: no se ha guardado nada.`);
  };

  return (
    <section
      data-testid="panel-automedir"
      className="rounded-lg border border-slate-200 bg-white p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="inline-flex items-center gap-2 text-sm font-semibold text-slate-950">
          <ScanLine className="h-4 w-4" />
          Automedición IA
        </h2>
        <span
          data-testid="automedir-estado"
          className={`rounded-full px-2.5 py-1 text-[11px] font-medium ${
            estado?.configurada
              ? "bg-emerald-50 text-emerald-800"
              : "bg-slate-100 text-slate-600"
          }`}
        >
          {estadoTexto}
        </span>
      </div>

      <p className="mt-1 text-xs text-slate-500">
        Solo tras tu clic, el servidor envía una copia de la imagen del plano al
        proveedor de visión configurado. El fichero original no sale del
        servidor. Nada se aplica automáticamente: revisa y decide elemento a
        elemento.
      </p>

      {avisoPlano && (
        <p
          data-testid="automedir-aviso-plano"
          className="mt-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
        >
          El plano abierto es {avisoPlano}: el servidor no lo convierte a imagen,
          así que «Automedir plano» responderá 415. Sube un PNG, JPG o WebP para
          usar la visión, o mide a mano.
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-end gap-2">
        <div className="min-w-[220px] flex-1">
          <label
            htmlFor="automedir-buscar"
            className="block text-xs font-medium text-slate-600"
          >
            Buscar en el plano
          </label>
          <input
            id="automedir-buscar"
            data-testid="automedir-buscar"
            className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
            value={buscar}
            maxLength={200}
            placeholder="Opcional: salones, muros, puertas…"
            onChange={(evento) => setBuscar(evento.target.value)}
          />
        </div>
        <button
          type="button"
          data-testid="btn-automedir"
          onClick={() => void ejecutar()}
          disabled={!proyectoId || ejecutando}
          className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <ScanLine className="h-3.5 w-3.5" />
          {ejecutando ? "Midiendo…" : "Automedir plano"}
        </button>
      </div>

      {mensaje && (
        <p
          data-testid="automedir-mensaje"
          role="status"
          className="mt-2 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-700"
        >
          {mensaje}
        </p>
      )}

      {resultado && (
        <div className="mt-3 space-y-2">
          <p
            data-testid="automedir-descartados"
            className="text-xs text-slate-600"
          >
            {resultado.elementos.length} elementos válidos · {resultado.descartados}{" "}
            descartados por inválidos · modelo {resultado.modelo}
          </p>

          {resultado.aviso && (
            <p
              data-testid="automedir-aviso"
              className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
            >
              {resultado.aviso}
            </p>
          )}

          <div
            data-testid="automedir-elementos"
            className="divide-y divide-slate-100 rounded-md border border-slate-200"
          >
            {pendientes.length === 0 && (
              <p className="px-3 py-3 text-xs text-slate-500">
                No quedan elementos pendientes.
              </p>
            )}
            {pendientes.map((pendiente, indice) => (
              <div
                key={pendiente.id}
                data-testid={`automedir-elemento-${indice}`}
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-2"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-slate-900">
                    {pendiente.elemento.etiqueta}
                  </p>
                  <p className="text-[11px] text-slate-500">
                    {ETIQUETA_TIPO[pendiente.elemento.tipo]} ·{" "}
                    {pendiente.elemento.poligono.length} punto(s) · confianza{" "}
                    {pendiente.elemento.confianza === null
                      ? "—"
                      : pendiente.elemento.confianza.toFixed(2)}
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    data-testid={`btn-automedir-aplicar-${indice}`}
                    onClick={() => void aplicar(indice)}
                    disabled={aplicando}
                    className="rounded-md bg-slate-900 px-2.5 py-1.5 text-[11px] font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                  >
                    Aplicar
                  </button>
                  <button
                    type="button"
                    data-testid={`btn-automedir-descartar-${indice}`}
                    onClick={() => descartar(indice)}
                    disabled={aplicando}
                    className="rounded-md border border-slate-300 px-2.5 py-1.5 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    Descartar
                  </button>
                </div>
              </div>
            ))}
          </div>
          <p className="text-[11px] text-slate-500">
            Aplicar escala las coordenadas normalizadas al lienzo y guarda con el
            PUT de la mesa (origen «ia» y confianza del modelo). El valor lo
            calcula el servidor; el cliente no recalcula mediciones.
          </p>
        </div>
      )}
    </section>
  );
}
