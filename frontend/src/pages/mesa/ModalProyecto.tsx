import { FileUp, Upload, X } from "lucide-react";
import { useRef, useState, type ChangeEvent, type DragEvent } from "react";

import { Modal } from "@/components/Modal";

interface ModalProyectoProps {
  creando: boolean;
  onCerrar: () => void;
  /** Devuelve el mensaje de error, o `null` si el proyecto se creó. */
  onCrear: (nombre: string, fichero: File | null) => Promise<string | null>;
}

const claseCampo =
  "w-full rounded-md border border-borde bg-panel px-3 py-2 text-sm text-tinta outline-none placeholder:text-tinta-3 focus:border-acento";

function tamanoLegible(bytes: number): string {
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

/**
 * Alta de proyecto en modal. El formulario no vive en la barra lateral: la
 * lista de proyectos queda limpia y el alta se pide de forma explícita.
 */
export function ModalProyecto({
  creando,
  onCerrar,
  onCrear,
}: ModalProyectoProps) {
  const [nombre, setNombre] = useState("");
  const [fichero, setFichero] = useState<File | null>(null);
  const [arrastrando, setArrastrando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const elegir = (evento: ChangeEvent<HTMLInputElement>) => {
    setFichero(evento.target.files?.[0] ?? null);
    setError(null);
  };

  const soltar = (evento: DragEvent<HTMLDivElement>) => {
    evento.preventDefault();
    setArrastrando(false);
    const archivo = evento.dataTransfer.files?.[0];
    if (archivo) {
      setFichero(archivo);
      setError(null);
    }
  };

  const crear = async () => {
    setError(null);
    const fallo = await onCrear(nombre.trim(), fichero);
    if (fallo) {
      setError(fallo);
    }
  };

  return (
    <Modal
      titulo="Nuevo proyecto"
      descripcion="Ponle nombre y adjunta el plano si ya lo tienes. También puedes crear el proyecto sin plano y medir sobre el lienzo."
      onClose={onCerrar}
      tamano="md"
    >
      <form
        className="space-y-4"
        onSubmit={(evento) => {
          evento.preventDefault();
          if (!creando) {
            void crear();
          }
        }}
      >
        <div>
          <label
            htmlFor="mesa-nombre"
            className="mb-1 block text-xs font-medium text-tinta-2"
          >
            Nombre del proyecto
          </label>
          <input
            id="mesa-nombre"
            className={claseCampo}
            value={nombre}
            onChange={(evento) => setNombre(evento.target.value)}
            placeholder="Proyecto sin nombre"
            maxLength={160}
            autoFocus
          />
        </div>

        <div>
          <label
            htmlFor="mesa-plano"
            className="mb-1 block text-xs font-medium text-tinta-2"
          >
            Plano (PNG, JPG, WebP o PDF)
          </label>
          <input
            id="mesa-plano"
            ref={inputRef}
            type="file"
            accept=".png,.jpg,.jpeg,.webp,.pdf,.dxf"
            className="block w-full text-xs text-tinta-2 file:mr-2 file:rounded-md file:border-0 file:bg-panel-2 file:px-3 file:py-2 file:text-xs file:font-medium file:text-tinta-2"
            onChange={elegir}
            disabled={creando}
          />
          <p className="mt-1 text-[11px] text-tinta-3">
            Máximo 25 MB. También .dxf: se abre vectorial, con unidades y capas.
          </p>
        </div>

        <div
          onDragOver={(evento) => {
            evento.preventDefault();
            setArrastrando(true);
          }}
          onDragLeave={() => setArrastrando(false)}
          onDrop={soltar}
          onClick={() => inputRef.current?.click()}
          className={`flex cursor-pointer items-center gap-2 rounded-lg border border-dashed px-3 py-3 text-xs ${
            arrastrando
              ? "border-acento bg-acento/5 text-tinta"
              : "border-borde text-tinta-3 hover:border-acento/60 hover:bg-panel-2/60"
          }`}
        >
          <Upload className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="min-w-0 flex-1">
            {fichero
              ? `${fichero.name} · ${tamanoLegible(fichero.size)}`
              : "Arrastra aquí un plano o haz clic para elegirlo"}
          </span>
          {fichero ? (
            <button
              type="button"
              aria-label="Quitar plano"
              onClick={(evento) => {
                evento.stopPropagation();
                setFichero(null);
                if (inputRef.current) {
                  inputRef.current.value = "";
                }
              }}
              className="rounded p-1 text-tinta-3 hover:bg-panel hover:text-tinta"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          ) : (
            <FileUp className="h-4 w-4 shrink-0" aria-hidden="true" />
          )}
        </div>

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
            disabled={creando}
            className="rounded-md border border-borde bg-panel-2 px-3 py-2 text-xs font-medium text-tinta-2 hover:border-acento/60 disabled:opacity-50"
          >
            Cancelar
          </button>
          <button
            type="submit"
            disabled={creando}
            className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            <FileUp className="h-3.5 w-3.5" aria-hidden="true" />
            {creando ? "Creando…" : "Crear proyecto"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
