import { useQuery } from "@tanstack/react-query";
import { Bot, Mic, Send, Trash2, Volume2 } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { enviarChat, mensajeChatError } from "@/api/chat";
import { listarProyectos } from "@/api/mesa";
import type { MensajeChat } from "@/types/chat";

interface AlternativaVoz {
  transcript: string;
}

interface ResultadoVoz {
  resultIndex: number;
  results: {
    length: number;
    [indice: number]: {
      [alternativa: number]: AlternativaVoz;
    };
  };
}

interface ReconocimientoVoz {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((evento: ResultadoVoz) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
}

type ConstructorReconocimiento = new () => ReconocimientoVoz;

function constructorReconocimiento(): ConstructorReconocimiento | null {
  const ventana = window as unknown as {
    SpeechRecognition?: ConstructorReconocimiento;
    webkitSpeechRecognition?: ConstructorReconocimiento;
  };
  return ventana.SpeechRecognition ?? ventana.webkitSpeechRecognition ?? null;
}

function soportaLectura(): boolean {
  return (
    typeof window.speechSynthesis !== "undefined" &&
    typeof window.SpeechSynthesisUtterance !== "undefined"
  );
}

export default function Asistente() {
  const [searchParams] = useSearchParams();
  const { data: proyectos = [], isLoading } = useQuery({
    queryKey: ["mesa", "proyectos"],
    queryFn: listarProyectos,
  });

  const [proyectoId, setProyectoId] = useState(
    () => searchParams.get("proyecto") ?? "",
  );
  const [mensajes, setMensajes] = useState<MensajeChat[]>([]);
  const [entrada, setEntrada] = useState("");
  const [cargando, setCargando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [vozEstado, setVozEstado] = useState<string | null>(null);
  const [escuchando, setEscuchando] = useState(false);
  const reconocimientoRef = useRef<ReconocimientoVoz | null>(null);
  const finRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    finRef.current?.scrollIntoView({ block: "nearest" });
  }, [mensajes, cargando]);

  const enviar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    const texto = entrada.trim();
    if (!texto || cargando) {
      return;
    }

    const conUsuario: MensajeChat[] = [
      ...mensajes,
      { role: "user", content: texto },
    ];
    setMensajes(conUsuario);
    setEntrada("");
    setError(null);
    setCargando(true);
    try {
      // La conversación vive solo en el cliente y se recorta a 12 al enviar.
      const respuesta = await enviarChat(
        conUsuario.slice(-12),
        proyectoId || null,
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

  const dictar = () => {
    const Constructor = constructorReconocimiento();
    if (!Constructor) {
      setVozEstado(
        "Este navegador no soporta dictado por voz. Puedes escribir el mensaje.",
      );
      return;
    }
    if (escuchando) {
      reconocimientoRef.current?.stop();
      return;
    }

    const reconocimiento = new Constructor();
    reconocimiento.lang = "es-ES";
    reconocimiento.continuous = false;
    reconocimiento.interimResults = false;
    reconocimiento.onresult = (evento) => {
      let texto = "";
      for (let indice = evento.resultIndex; indice < evento.results.length; indice++) {
        texto += evento.results[indice][0].transcript;
      }
      if (texto.trim()) {
        setEntrada((actual) => `${actual} ${texto.trim()}`.trim());
        setVozEstado("Dictado listo: revisa el texto y pulsa Enviar.");
      }
    };
    reconocimiento.onend = () => setEscuchando(false);
    reconocimiento.onerror = () => {
      setEscuchando(false);
      setVozEstado("No se pudo dictar. Revisa el permiso del micrófono.");
    };
    reconocimientoRef.current = reconocimiento;
    setEscuchando(true);
    setVozEstado("Escuchando… habla ahora.");
    try {
      reconocimiento.start();
    } catch {
      setEscuchando(false);
      setVozEstado("No se pudo iniciar el dictado.");
    }
  };

  const leer = () => {
    if (!soportaLectura()) {
      setVozEstado("Este navegador no soporta lectura en voz alta.");
      return;
    }
    const ultima = [...mensajes]
      .reverse()
      .find((mensaje) => mensaje.role === "assistant");
    if (!ultima) {
      setVozEstado("Todavía no hay una respuesta que leer.");
      return;
    }
    window.speechSynthesis.cancel();
    const locucion = new window.SpeechSynthesisUtterance(
      ultima.content.slice(0, 500),
    );
    locucion.lang = "es-ES";
    locucion.rate = 1.05;
    window.speechSynthesis.speak(locucion);
    setVozEstado("Leyendo la última respuesta…");
  };

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-slate-950">
            <Bot className="h-6 w-6" />
            Asistente
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-600">
            Pregunta sobre la obra o consulta en general. Las cifras las
            producen las herramientas de la aplicación y las citas solo salen
            del registro de comprobaciones. La conversación no se guarda en el
            servidor.
          </p>
        </div>
        <Link
          to="/oficina/mesa"
          className="rounded-md border border-slate-200 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Ir a la mesa
        </Link>
      </header>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <label
          htmlFor="chat-proyecto"
          className="block text-xs font-medium text-slate-600"
        >
          Proyecto
        </label>
        <select
          id="chat-proyecto"
          value={proyectoId}
          onChange={(evento) => setProyectoId(evento.target.value)}
          disabled={isLoading}
          className="mt-1 w-full max-w-md rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
        >
          <option value="">Sin proyecto (consulta general)</option>
          {proyectos.map((proyecto) => (
            <option key={proyecto.id} value={proyecto.id}>
              {proyecto.nombre}
            </option>
          ))}
        </select>
        <p className="mt-1 text-[11px] text-slate-500">
          Con un proyecto, el servidor adjunta sus mediciones y comprobaciones.
          El navegador solo envía los mensajes y el identificador del proyecto.
        </p>
      </section>

      {error && (
        <div
          data-testid="error-chat"
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900"
        >
          {error}
        </div>
      )}

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="max-h-[55vh] space-y-3 overflow-y-auto pr-1">
          {mensajes.length === 0 && (
            <p className="rounded-md bg-slate-50 px-3 py-2 text-sm text-slate-600">
              Dime qué necesitas de esta obra. Ejemplos: «¿qué falta para
              cerrar el informe?», «explícame las mediciones del muro» o
              «¿qué significa el resultado de la comprobación de cubierta?».
            </p>
          )}
          {mensajes.map((mensaje, indice) => (
            <article
              key={indice}
              className={
                mensaje.role === "user"
                  ? "ml-auto max-w-[92%] rounded-lg border border-amber-200 bg-amber-50 px-3 py-2"
                  : "mr-auto max-w-[92%] rounded-lg border border-slate-200 bg-slate-50 px-3 py-2"
              }
            >
              <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500">
                {mensaje.role === "user" ? "Tú" : "Asistente"}
              </p>
              {/* Texto plano: nunca dangerouslySetInnerHTML. */}
              <div
                data-testid={
                  mensaje.role === "assistant"
                    ? "mensaje-asistente"
                    : "mensaje-usuario"
                }
                className="whitespace-pre-wrap break-words text-sm text-slate-900"
              >
                {mensaje.content}
              </div>
            </article>
          ))}
          {cargando && (
            <p className="text-xs text-slate-500">El asistente está pensando…</p>
          )}
          <div ref={finRef} />
        </div>

        <form onSubmit={(evento) => void enviar(evento)} className="mt-4 space-y-2">
          <label
            htmlFor="chat-mensaje"
            className="block text-xs font-medium text-slate-600"
          >
            Mensaje
          </label>
          <textarea
            id="chat-mensaje"
            value={entrada}
            onChange={(evento) => setEntrada(evento.target.value)}
            rows={3}
            placeholder="Pregunta sobre esta obra…"
            className="w-full resize-y rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200"
          />
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={dictar}
              className="inline-flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Mic className="h-4 w-4" />
              {escuchando ? "Parar" : "Dictar"}
            </button>
            <button
              type="button"
              onClick={leer}
              className="inline-flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Volume2 className="h-4 w-4" />
              Leer
            </button>
            <button
              type="submit"
              disabled={cargando || !entrada.trim()}
              className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
              {cargando ? "Enviando…" : "Enviar"}
            </button>
            {mensajes.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setMensajes([]);
                  setError(null);
                  setVozEstado(null);
                }}
                className="inline-flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Trash2 className="h-4 w-4" />
                Limpiar
              </button>
            )}
          </div>
          {vozEstado && (
            <p
              data-testid="voz-estado"
              role="status"
              className="text-xs text-slate-500"
            >
              {vozEstado}
            </p>
          )}
        </form>
      </section>
    </div>
  );
}
