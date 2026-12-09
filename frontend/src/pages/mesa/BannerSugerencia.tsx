import { Lightbulb } from "lucide-react";

import type { Sugerencia } from "@/types/mesa";

interface BannerSugerenciaProps {
  sugerencia: Sugerencia;
  onAplicar: () => void;
  onIgnorar: () => void;
}

export function BannerSugerencia({
  sugerencia,
  onAplicar,
  onIgnorar,
}: BannerSugerenciaProps) {
  return (
    <div
      data-testid="banner-sugerencia"
      className="flex items-start gap-3 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950"
    >
      <Lightbulb className="mt-0.5 h-4 w-4 shrink-0" />
      <p className="flex-1">{sugerencia.texto}</p>
      <div className="flex shrink-0 gap-2">
        {sugerencia.accion && (
          <button
            type="button"
            onClick={onAplicar}
            className="rounded-md bg-amber-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-800"
          >
            Aplicar
          </button>
        )}
        <button
          type="button"
          onClick={onIgnorar}
          className="rounded-md border border-amber-300 px-3 py-1.5 text-xs font-medium text-amber-900 hover:bg-amber-100"
        >
          Ignorar
        </button>
      </div>
    </div>
  );
}
