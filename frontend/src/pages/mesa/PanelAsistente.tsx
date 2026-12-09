import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  AlertCircle,
  Loader2,
  Send,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";

import { enviarChat, mensajeChatError } from "@/api/chat";
import type { MensajeChat } from "@/types/chat";

interface Props {
  abierto: boolean;
  proyectoId: string;
  /** Línea con el estado que el asistente recibe del proyecto abierto. */
  contexto: string;
  guardar: (silencioso?: boolean) => Promise<boolean>;
  onCerrar: () => void;
}

const SUGERENCIAS = [
  "Resume el estado de la obra y qué falta por cerrar.",
  "Revisa las mediciones: precios, capítulos y partidas duplicadas.",
  "¿Qué comprobaciones tienen datos incompletos?",
  "Explícame la escala y cómo se han calculado las cantidades.",
];

export function PanelAsistente({
  abierto,
  proyectoId,
  contexto,
  guardar,
  onCerrar,
}: Props) {
  const [mensajes, setMensajes] = useState<MensajeChat[]>([]);
  const [entrada, setEntrada] = useState("");
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const entradaRef = useRef<HTMLTextAreaElement | null>(null);
  const finRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (abierto) {
      entradaRef.current?.focus();
    }
  }, [abierto]);

  useEffect(() => {
    finRef.current?.scrollIntoView({ block: "nearest" });
  }, [mensajes, cargando]);

  const enviar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    const texto = entrada.trim();
    if (!texto || cargando) {
      return;
    }

    setError(null);
    setCargando(true);
    try {
      // El contexto lo construye el servidor desde el proyecto guardado.
      // Volcamos la mesa primero para que vea lo mismo que el usuario.
      const guardado = await guardar(true);
      if (!guardado) {
        setError(
          "No se pudo guardar el proyecto. El asistente necesita el estado actual de la mesa.",
        );
        return;
      }

      const conUsuario: MensajeChat[] = [
        ...mensajes,
        { role: "user", content: texto },
      ];
      setMensajes(conUsuario);
      setEntrada("");
      const respuesta = await enviarChat(
        conUsuario.slice(-12),
        proyectoId,
      );
      setMensajes([
        ...conUsuario,
        { role: "assistant", content: respuesta.respuesta },
      ]);
    } catch (fallo) {
      setError(mensajeChatError(fallo));
    } finally {
      setCargando(false);
    }
  };

  const limpiar = () => {
    setMensajes([]);
    setEntrada("");
    setError(null);
  };

  return (
    <aside
      id="panel-asistente"
      data-testid="panel-asistente"
      aria-label="Asistente de la mesa"
      aria-hidden={!abierto}
      onKeyDown={(evento) => {
        if (evento.key === "Escape") {
          onCerrar();
        }
      }}
      className={
        abierto
          ? "fixed inset-y-0 right-0 z-40 flex w-[min(92vw,400px)] flex-col border-l border-borde bg-panel shadow-2xl lg:static lg:z-auto lg:w-[380px] lg:shadow-none"
          : "hidden"
      }
    >
      <header className="flex flex-none items-start justify-between gap-2 border-b border-borde px-3 py-2.5">
        <div className="min-w-0">
          <h2 className="flex items-center gap-1.5 text-sm font-semibold text-tinta">
            <Sparkles className="h-4 w-4 text-acento" aria-hidden="true" />
            Asistente de la mesa
          </h2>
          <p
            data-testid="asistente-contexto"
            className="mt-0.5 break-words text-[11px] leading-4 text-tinta-3"
          >
            {contexto}
          </p>
        </div>
        <button
          type="button"
          onClick={onCerrar}
          aria-label="Cerrar asistente"
          className="rounded-md p-1 text-tinta-3 hover:bg-panel-2 hover:text-tinta"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </header>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
        {mensajes.length === 0 ? (
          <div className="space-y-3">
            <p className="rounded-lg border border-acento/30 bg-acento/5 p-3 text-xs leading-5 text-tinta-2">
              Pregúntale por lo que tienes abierto: mediciones, escala,
              capítulos, comprobaciones o el siguiente paso. Antes de
              responder, la mesa guarda los cambios pendientes para que el
              asistente vea el mismo estado que tú.
            </p>
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-tinta-3">
                Atajos
              </p>
              <div className="mt-1.5 flex flex-col gap-1.5">
                {SUGERENCIAS.map((sugerencia) => (
                  <button
                    key={sugerencia}
                    type="button"
                    onClick={() => {
                      setEntrada(sugerencia);
                      entradaRef.current?.focus();
                    }}
                    className="rounded-md border border-borde bg-panel-2 px-2.5 py-2 text-left text-xs leading-5 text-tinta-2 hover:border-acento/60 hover:text-tinta"
                  >
                    {sugerencia}
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          mensajes.map((mensaje, indice) => (
            <article
              key={indice}
              className={
                mensaje.role === "user"
                  ? "ml-auto max-w-[92%] rounded-lg border border-acento/30 bg-acento/10 px-3 py-2"
                  : "mr-auto max-w-[92%] rounded-lg border border-borde bg-panel-2 px-3 py-2"
              }
            >
              <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tinta-3">
                {mensaje.role === "user" ? "Tú" : "Asistente"}
              </p>
              {/* Texto plano: nunca dangerouslySetInnerHTML. */}
              <div
                data-testid={
                  mensaje.role === "assistant"
                    ? "asistente-mensaje"
                    : "asistente-mensaje-usuario"
                }
                className="whitespace-pre-wrap break-words text-sm text-tinta"
              >
                {mensaje.content}
              </div>
            </article>
          ))
        )}

        {cargando ? (
          <p className="flex items-center gap-2 text-xs text-tinta-3">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            Guardando la mesa y consultando…
          </p>
        ) : null}
        <div ref={finRef} />
      </div>

      <form
        onSubmit={(evento) => void enviar(evento)}
        className="flex-none space-y-2 border-t border-borde p-3"
      >
        {error ? (
          <div
            role="alert"
            data-testid="asistente-error"
            className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-800"
          >
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{error}</span>
          </div>
        ) : null}

        <label htmlFor="asistente-mensaje" className="sr-only">
          Pregunta al asistente
        </label>
        <textarea
          id="asistente-mensaje"
          ref={entradaRef}
          aria-label="Pregunta al asistente"
          rows={2}
          value={entrada}
          placeholder="Pregunta sobre esta obra…"
          onChange={(evento) => setEntrada(evento.target.value)}
          onKeyDown={(evento) => {
            if (evento.key === "Enter" && !evento.shiftKey) {
              evento.preventDefault();
              evento.currentTarget.form?.requestSubmit();
            }
          }}
          className="w-full resize-none rounded-md border border-borde bg-panel-2 px-2.5 py-2 text-xs outline-none focus:border-acento focus:ring-2 focus:ring-acento/20"
        />
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={limpiar}
            disabled={mensajes.length === 0 || cargando}
            className="inline-flex items-center gap-1.5 rounded-md border border-borde px-2.5 py-1.5 text-xs font-medium text-tinta-2 hover:border-acento/60 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            Limpiar
          </button>
          <button
            type="submit"
            disabled={cargando || !entrada.trim()}
            className="inline-flex items-center gap-1.5 rounded-md bg-acento px-3 py-1.5 text-xs font-semibold text-tinta hover:bg-acento-osc disabled:opacity-50"
          >
            {cargando ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {cargando ? "Consultando…" : "Enviar"}
          </button>
        </div>
      </form>
    </aside>
  );
}
