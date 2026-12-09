import { useState, type FormEvent } from "react";

interface ModalCalibracionProps {
  px: number;
  onCancelar: () => void;
  onAplicar: (valor: number, unidad: string) => Promise<void>;
}

export function ModalCalibracion({
  px,
  onCancelar,
  onAplicar,
}: ModalCalibracionProps) {
  const [valor, setValor] = useState("");
  const [unidad, setUnidad] = useState("m");
  const [error, setError] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);

  const enviar = async (evento: FormEvent) => {
    evento.preventDefault();
    const numero = Number.parseFloat(valor.replace(",", "."));
    if (!Number.isFinite(numero) || numero <= 0) {
      setError("Introduce la longitud real de la cota (> 0).");
      return;
    }
    setEnviando(true);
    setError(null);
    try {
      await onAplicar(numero, unidad);
    } catch {
      setError("No se pudo calibrar la escala.");
    } finally {
      setEnviando(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 p-4">
      <form
        onSubmit={(evento) => void enviar(evento)}
        className="w-full max-w-md rounded-lg bg-white p-5 shadow-xl"
        aria-label="Calibrar escala"
      >
        <h2 className="text-lg font-semibold text-slate-950">Calibrar escala</h2>
        <p className="mt-1 text-xs text-slate-500">
          La cota dibujada mide {px.toFixed(1)} px en el plano. Indica su
          distancia real.
        </p>

        <div className="mt-4 space-y-3">
          <div>
            <label
              htmlFor="cal-valor"
              className="block text-xs font-medium text-slate-600"
            >
              Distancia real
            </label>
            <input
              id="cal-valor"
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
              value={valor}
              onChange={(evento) => setValor(evento.target.value)}
              inputMode="decimal"
              autoFocus
            />
          </div>
          <div>
            <label
              htmlFor="cal-unidad"
              className="block text-xs font-medium text-slate-600"
            >
              Unidad
            </label>
            <select
              id="cal-unidad"
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              value={unidad}
              onChange={(evento) => setUnidad(evento.target.value)}
            >
              <option value="m">metros</option>
              <option value="cm">centímetros</option>
              <option value="mm">milímetros</option>
              <option value="ft">pies</option>
            </select>
          </div>
          {error && <p className="text-xs text-red-700">{error}</p>}
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancelar}
            className="rounded-md border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Cancelar
          </button>
          <button
            type="submit"
            disabled={enviando}
            className="rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {enviando ? "Calibrando…" : "Aplicar calibración"}
          </button>
        </div>
      </form>
    </div>
  );
}
