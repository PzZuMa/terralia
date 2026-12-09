import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";

type Tamano = "sm" | "md" | "lg";

const TAMANOS: Record<Tamano, string> = {
  sm: "max-w-md",
  md: "max-w-xl",
  lg: "max-w-3xl",
};

interface ModalProps {
  titulo: string;
  descripcion?: string;
  onClose: () => void;
  children: ReactNode;
  tamano?: Tamano;
}

/**
 * Modal compartido del backoffice. Se monta en `document.body` para no quedar
 * recortado por contenedores con scroll y bloquea el fondo mientras está
 * abierto.
 */
export function Modal({
  titulo,
  descripcion,
  onClose,
  children,
  tamano = "md",
}: ModalProps) {
  const tituloId = useId();
  const descripcionId = useId();
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const overflowPrevio = document.body.style.overflow;
    const focoPrevio = document.activeElement as HTMLElement | null;
    document.body.style.overflow = "hidden";

    const panel = panelRef.current;
    if (panel && !panel.contains(document.activeElement)) {
      panel.focus();
    }

    return () => {
      document.body.style.overflow = overflowPrevio;
      focoPrevio?.focus?.();
    };
  }, []);

  useEffect(() => {
    const alPulsar = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    document.addEventListener("keydown", alPulsar);

    return () => document.removeEventListener("keydown", alPulsar);
  }, [onClose]);

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/60 p-4 backdrop-blur-[2px] sm:items-center"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={tituloId}
        aria-describedby={descripcion ? descripcionId : undefined}
        tabIndex={-1}
        className={`my-auto w-full ${TAMANOS[tamano]} rounded-xl border border-borde bg-panel shadow-[0_10px_30px_rgba(15,23,42,.18)] outline-none`}
      >
        <div className="flex items-start justify-between gap-4 border-b border-borde px-5 py-4">
          <div>
            <h2 id={tituloId} className="text-lg font-semibold text-tinta">
              {titulo}
            </h2>
            {descripcion ? (
              <p
                id={descripcionId}
                className="mt-1 max-w-prose text-xs leading-5 text-tinta-3"
              >
                {descripcion}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Cerrar"
            className="rounded-md p-1 text-tinta-3 hover:bg-panel-2 hover:text-tinta"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
      </div>
    </div>,
    document.body,
  );
}
