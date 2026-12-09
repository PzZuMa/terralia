import { PencilLine } from "lucide-react";
import { useState } from "react";

import { Modal } from "@/components/Modal";
import type { Medicion } from "@/types/mesa";

interface ModalMedicionProps {
  item: Medicion;
  onCerrar: () => void;
  /** Devuelve el mensaje de error, o `null` si se guardó. */
  onGuardar: (cambios: {
    etiqueta: string;
    precio: number;
    desperdicio: number;
  }) => Promise<string | null>;
}

const ETIQUETA_TIPO: Record<Medicion["tipo"], string> = {
  longitud: "Longitud",
  area: "Área",
  recuento: "Recuento",
  ifc: "Partida IFC",
  bc3: "Partida BC3",
};

const claseCampo =
  "w-full rounded-md border border-borde bg-panel px-3 py-2 text-sm text-tinta outline-none placeholder:text-tinta-3 focus:border-acento";

function numero(valor: number): string {
  return valor.toLocaleString("es-ES", { maximumFractionDigits: 2 });
}

/**
 * Edición de una medición existente. El cliente no recalcula el valor: solo
 * cambia etiqueta, precio y desperdicio; el servidor devuelve la medición
 * recalculada al guardar el proyecto.
 */
export function ModalMedicion({
  item,
  onCerrar,
  onGuardar,
}: ModalMedicionProps) {
  const [etiqueta, setEtiqueta] = useState(item.etiqueta);
  const [precio, setPrecio] = useState(String(item.precio));
  const [desperdicio, setDesperdicio] = useState(String(item.desperdicio));
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const guardar = async () => {
    setError(null);
    const etiquetaLimpia = etiqueta.trim();
    const precioNumero = Number(precio.replace(",", "."));
    const desperdicioNumero = Number(desperdicio.replace(",", "."));
    if (!etiquetaLimpia) {
      setError("La etiqueta no puede quedar vacía.");
      return;
    }
    if (!Number.isFinite(precioNumero) || precioNumero < 0) {
      setError("El precio debe ser un número mayor o igual que cero.");
      return;
    }
    if (!Number.isFinite(desperdicioNumero) || desperdicioNumero < 0) {
      setError("El desperdicio debe ser un número mayor o igual que cero.");
      return;
    }
    setGuardando(true);
    try {
      const fallo = await onGuardar({
        etiqueta: etiquetaLimpia,
        precio: precioNumero,
        desperdicio: desperdicioNumero,
      });
      if (fallo) {
        setError(fallo);
      }
    } finally {
      setGuardando(false);
    }
  };

  return (
    <Modal
      titulo="Editar medición"
      descripcion="El valor y la unidad los calcula el servidor con la geometría y la escala. Aquí puedes ajustar la etiqueta y el precio."
      onClose={onCerrar}
      tamano="sm"
    >
      <form
        className="space-y-4"
        onSubmit={(evento) => {
          evento.preventDefault();
          if (!guardando) {
            void guardar();
          }
        }}
      >
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-panel-2 px-3 py-2 text-xs text-tinta-2">
          <span className="font-medium text-tinta">{ETIQUETA_TIPO[item.tipo]}</span>
          <span aria-hidden="true">·</span>
          <span>
            Valor calculado:{" "}
            <b className="text-tinta">
              {item._local
                ? "pendiente de guardar"
                : `${numero(item.valor)} ${item.unidad}`}
            </b>
          </span>
          {item.origen ? (
            <span className="ml-auto rounded bg-panel px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-tinta-3">
              {item.origen}
            </span>
          ) : null}
        </div>

        <div>
          <label
            htmlFor="medicion-etiqueta"
            className="mb-1 block text-xs font-medium text-tinta-2"
          >
            Etiqueta
          </label>
          <input
            id="medicion-etiqueta"
            className={claseCampo}
            value={etiqueta}
            onChange={(evento) => setEtiqueta(evento.target.value)}
            maxLength={240}
            autoFocus
          />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label
              htmlFor="medicion-precio"
              className="mb-1 block text-xs font-medium text-tinta-2"
            >
              Precio unitario (€)
            </label>
            <input
              id="medicion-precio"
              type="number"
              min="0"
              step="0.01"
              inputMode="decimal"
              className={claseCampo}
              value={precio}
              onChange={(evento) => setPrecio(evento.target.value)}
            />
          </div>
          <div>
            <label
              htmlFor="medicion-desperdicio"
              className="mb-1 block text-xs font-medium text-tinta-2"
            >
              Desperdicio (%)
            </label>
            <input
              id="medicion-desperdicio"
              type="number"
              min="0"
              step="0.1"
              inputMode="decimal"
              className={claseCampo}
              value={desperdicio}
              onChange={(evento) => setDesperdicio(evento.target.value)}
            />
          </div>
        </div>

        <p className="text-[11px] leading-5 text-tinta-3">
          El precio y el desperdicio se aplican al exportar a BC3 y al generar el
          dossier. No cambian la cantidad medida.
        </p>

        {error && (
          <p
            role="alert"
            className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900"
          >
            {error}
          </p>
        )}

        <div className="flex items-center justify-end gap-2 border-t border-borde pt-3">
          <button
            type="button"
            onClick={onCerrar}
            disabled={guardando}
            className="rounded-md border border-borde bg-panel-2 px-3 py-2 text-xs font-medium text-tinta-2 hover:border-acento/60 disabled:opacity-50"
          >
            Cancelar
          </button>
          <button
            type="submit"
            disabled={guardando}
            className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            <PencilLine className="h-3.5 w-3.5" aria-hidden="true" />
            {guardando ? "Guardando…" : "Guardar cambios"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
