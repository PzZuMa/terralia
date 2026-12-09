import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Mic, Plus, Trash2 } from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";

import {
  borrarEntradaDiario,
  crearEntradaDiario,
  descargarAdjunto,
  listarDiario,
} from "@/api/ex07";
import { mensajeError } from "@/api/errores";
import { Modal } from "@/components/Modal";
import { fechaHoraCorta, idCorto } from "@/lib/fechas";
import { usePreferencias } from "@/lib/preferencias";
import { interpretarDictado } from "@/lib/dictado";
import { comprimirFoto, MAX_FOTOS } from "@/lib/fotos";
import type {
  AdjuntoDiario,
  EntradaDiario,
  EntradaDiarioAlta,
  FotoEntrada,
} from "@/types/ex07";

import { useExpedientes } from "./useExpedientes";

const clase =
  "w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200";

const TIPOS = ["visita", "incidencia", "nota"] as const;

function formatearFecha(iso: string): string {
  const fecha = new Date(iso);
  if (Number.isNaN(fecha.getTime())) {
    return iso.slice(0, 10);
  }
  return fecha.toLocaleDateString("es-ES", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

async function guardarBlob(adjunto: AdjuntoDiario): Promise<void> {
  const blob = await descargarAdjunto(adjunto.url);
  const url = URL.createObjectURL(blob);
  const enlace = document.createElement("a");
  enlace.href = url;
  enlace.download = adjunto.nombre ?? "foto";
  document.body.appendChild(enlace);
  enlace.click();
  enlace.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Miniatura({ adjunto }: { adjunto: AdjuntoDiario }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const [descargando, setDescargando] = useState(false);

  useEffect(() => {
    let activo = true;
    let objectUrl: string | null = null;
    descargarAdjunto(adjunto.url)
      .then((blob) => {
        if (!activo) {
          return;
        }
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      })
      .catch(() => {
        if (activo) {
          setError(true);
        }
      });
    return () => {
      activo = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [adjunto.url]);

  const descargar = async () => {
    setDescargando(true);
    try {
      await guardarBlob(adjunto);
    } catch {
      // La descarga fallida no debe romper la vista ni la consola.
    } finally {
      setDescargando(false);
    }
  };

  return (
    <button
      type="button"
      onClick={descargar}
      disabled={descargando}
      aria-label={`Descargar ${adjunto.nombre ?? "foto del diario"}`}
      title={`Descargar ${adjunto.nombre ?? "foto"} (${adjunto.kb} KB)`}
      className="group relative overflow-hidden rounded-md border border-slate-200 disabled:opacity-60"
    >
      {url ? (
        <img
          src={url}
          alt={adjunto.nombre ?? "foto del diario"}
          className="h-20 w-20 object-cover"
        />
      ) : (
        <span className="flex h-20 w-20 items-center justify-center px-1 text-center text-xs text-slate-500">
          {error ? "No se pudo cargar" : "Cargando..."}
        </span>
      )}
      <span className="absolute inset-x-0 bottom-0 flex items-center justify-center bg-slate-950/60 py-1 text-white opacity-0 transition group-hover:opacity-100">
        <Download className="h-4 w-4" />
      </span>
    </button>
  );
}

export default function Diario() {
  const queryClient = useQueryClient();
  const { preferencias } = usePreferencias();
  const { opciones, etiqueta } = useExpedientes();
  const [abierto, setAbierto] = useState(false);
  const [mensajeExito, setMensajeExito] = useState<string | null>(null);
  const [expedienteId, setExpedienteId] = useState("");
  const [tipo, setTipo] = useState<string>("visita");
  const [texto, setTexto] = useState("");
  const [archivos, setArchivos] = useState<File[]>([]);
  const [aviso, setAviso] = useState("");
  const [escuchando, setEscuchando] = useState(false);

  const entradaFotosRef = useRef<HTMLInputElement | null>(null);
  const botonGuardarRef = useRef<HTMLButtonElement | null>(null);
  const reconocimientoRef = useRef<SpeechRecognitionLike | null>(null);
  const baseRef = useRef("");
  const guardarAlFinalRef = useRef(false);
  // El dictado actualiza el estado y el ref a la vez: el clic de «y guardar»
  // llega desde el evento onend y debe ver el último texto, no el del render.
  const textoRef = useRef("");

  const consulta = useQuery({
    queryKey: ["oficina", "diario"],
    queryFn: listarDiario,
  });

  const invalidar = () =>
    queryClient.invalidateQueries({ queryKey: ["oficina", "diario"] });

  const crear = useMutation({
    mutationFn: (item: EntradaDiarioAlta) => crearEntradaDiario(item),
    onSuccess: async () => {
      await invalidar();
      textoRef.current = "";
      setTexto("");
      setArchivos([]);
      if (entradaFotosRef.current) {
        entradaFotosRef.current.value = "";
      }
      setAviso("");
      setEscuchando(false);
      setAbierto(false);
      setMensajeExito("✓ Guardada");
    },
  });

  const eliminar = useMutation({
    mutationFn: (id: string) => borrarEntradaDiario(id, true),
    onSuccess: invalidar,
  });

  useEffect(() => {
    return () => {
      reconocimientoRef.current?.stop();
    };
  }, []);

  const soportado = () =>
    typeof window !== "undefined" &&
    Boolean(window.SpeechRecognition || window.webkitSpeechRecognition);

  const iniciarDictado = () => {
    const Constructor =
      window.SpeechRecognition ?? window.webkitSpeechRecognition;
    if (!Constructor) {
      setAviso("Este navegador no soporta dictado (Chrome o Safari recientes)");
      return;
    }

    if (!reconocimientoRef.current) {
      const reconocimiento = new Constructor();
      reconocimiento.lang = "es-ES";
      reconocimiento.continuous = true;
      reconocimiento.interimResults = true;
      reconocimiento.onresult = (evento) => {
        let dictado = "";
        for (
          let indice = evento.resultIndex;
          indice < evento.results.length;
          indice += 1
        ) {
          dictado += evento.results[indice][0].transcript;
        }
        setTexto((baseRef.current + " " + dictado).trim());
        textoRef.current = (baseRef.current + " " + dictado).trim();

        const comando = interpretarDictado(dictado);
        if (comando.tipo) {
          setTipo(comando.tipo);
        }
        if (comando.guardar) {
          guardarAlFinalRef.current = true;
          setAviso("…guardando al terminar de hablar");
        }
      };
      reconocimiento.onend = () => {
        setEscuchando(false);
        if (guardarAlFinalRef.current) {
          guardarAlFinalRef.current = false;
          botonGuardarRef.current?.click();
        } else {
          setAviso("");
        }
      };
      reconocimiento.onerror = (evento) => {
        setEscuchando(false);
        const mensajes: Record<string, string> = {
          "not-allowed":
            "Permiso de micrófono denegado (candado de la barra de direcciones)",
          "no-speech": "No te he oído",
          "audio-capture": "No hay micrófono",
        };
        setAviso(mensajes[evento.error] ?? `Error de voz: ${evento.error}`);
      };
      reconocimientoRef.current = reconocimiento;
    }

    baseRef.current = textoRef.current.trim();
    setEscuchando(true);
    setAviso(
      "🎙 Escuchando… (di «visita», «incidencia» o «nota»; termina con «y guardar»)",
    );
    try {
      reconocimientoRef.current.start();
    } catch {
      // Un start duplicado no debe romper la vista.
    }
  };

  const alternarDictado = () => {
    if (!soportado()) {
      setAviso("Este navegador no soporta dictado (Chrome o Safari recientes)");
      return;
    }
    if (escuchando) {
      reconocimientoRef.current?.stop();
      setEscuchando(false);
      return;
    }
    iniciarDictado();
  };

  const elegirFotos = (evento: ChangeEvent<HTMLInputElement>) => {
    const seleccion = Array.from(evento.target.files ?? []);
    setArchivos(seleccion.slice(0, MAX_FOTOS));
    if (seleccion.length > MAX_FOTOS) {
      setAviso(`Máximo ${MAX_FOTOS} fotos por entrada.`);
    }
  };

  const enviar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    const limpio = textoRef.current.trim();
    if (!limpio) {
      setAviso("Escribe o dicta primero qué ha pasado");
      return;
    }

    setAviso(archivos.length ? "Comprimiendo fotos…" : "Guardando…");
    const fotos: FotoEntrada[] = [];
    for (const archivo of archivos.slice(0, MAX_FOTOS)) {
      try {
        fotos.push(await comprimirFoto(archivo));
      } catch (error) {
        setAviso(
          `Foto «${archivo.name}»: ${error instanceof Error ? error.message : "error"}`,
        );
      }
    }

    try {
      await crear.mutateAsync({
        fecha: new Date().toISOString(),
        tipo,
        texto: limpio,
        expedienteId: expedienteId || null,
        origen: "diario",
        fotos,
      });
    } catch {
      // El error de la mutación se muestra con mensajeError.
    }
  };

  const pedirBorrado = (entrada: EntradaDiario) => {
    if (
      preferencias.confirmarBorrado &&
      !window.confirm("¿Borrar esta entrada del diario?")
    ) {
      return;
    }
    eliminar.mutate(entrada.id);
  };

  const nuevaEntrada = () => {
    setExpedienteId("");
    setTipo("visita");
    setTexto("");
    textoRef.current = "";
    setArchivos([]);
    setAviso("");
    setMensajeExito(null);
    setAbierto(true);
  };

  const cerrarFormulario = () => {
    reconocimientoRef.current?.stop();
    setEscuchando(false);
    setAbierto(false);
    setAviso("");
  };

  const entradas = consulta.data ?? [];
  const grupos = new Map<string, EntradaDiario[]>();
  for (const entrada of entradas) {
    const clave = entrada.expedienteId ?? "_sin";
    const lista = grupos.get(clave) ?? [];
    lista.push(entrada);
    grupos.set(clave, lista);
  }

  const error = consulta.error ?? crear.error ?? eliminar.error;
  const tituloGrupo = (clave: string) =>
    clave === "_sin" ? "Sin expediente" : etiqueta(clave);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm font-medium text-slate-500">Oficina</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950">
            Diario de obra
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-500">
            Entradas ligeras de obra con foto y dictado en el navegador. Las
            fotos se comprimen antes de subirlas.
          </p>
        </div>
        <button
          type="button"
          onClick={nuevaEntrada}
          className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          <Plus className="h-4 w-4" />
          Nueva entrada
        </button>
      </header>

      {mensajeExito ? (
        <p role="status" className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
          {mensajeExito}
        </p>
      ) : null}

      {error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeError(error)}
        </p>
      ) : null}

      {consulta.isLoading ? (
        <p className="text-sm text-slate-500">Cargando el diario...</p>
      ) : grupos.size === 0 ? (
        <p className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-500">
          Todavía no hay entradas en el diario.
        </p>
      ) : (
        Array.from(grupos.entries()).map(([clave, items]) => (
          <section
            key={clave}
            aria-label={`Diario de ${tituloGrupo(clave)}`}
            className="rounded-lg border border-slate-200 bg-white p-4"
          >
            <h2 className="text-base font-semibold text-slate-950">
              {tituloGrupo(clave)}{" "}
              <span className="font-normal text-slate-400">
                ({items.length} entradas)
              </span>
            </h2>
            <div className="mt-2 divide-y divide-slate-100">
              {items
                .slice()
                .reverse()
                .map((entrada) => (
                  <article key={entrada.id} className="py-3">
                    <div className="flex flex-wrap items-baseline gap-2">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
                        {entrada.tipo ?? "nota"}
                      </span>
                      <b className="text-sm text-slate-900">
                        {formatearFecha(entrada.fecha)}
                      </b>
                      <span className="text-xs text-slate-500">
                        {entrada.creadoPor ?? entrada.usuario ?? "—"}
                      </span>
                      <span className="text-[11px] text-slate-400">
                        creada {fechaHoraCorta(entrada.creadoEn)}
                      </span>
                      {entrada.actualizadoEn !== entrada.creadoEn ? (
                        <span className="text-[11px] text-slate-400">
                          · editada {fechaHoraCorta(entrada.actualizadoEn)} por{" "}
                          {entrada.actualizadoPor ?? "—"}
                        </span>
                      ) : null}
                      {entrada.origen ? (
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-slate-500">
                          {entrada.origen}
                        </span>
                      ) : null}
                      <code
                        title={entrada.id}
                        className="font-mono text-[10px] text-slate-400"
                      >
                        {idCorto(entrada.id)}
                      </code>
                      <button
                        type="button"
                        aria-label={`Borrar entrada: ${entrada.texto.slice(0, 40)}`}
                        title="Borrar entrada"
                        disabled={eliminar.isPending}
                        onClick={() => pedirBorrado(entrada)}
                        className="ml-auto rounded-md p-1 text-slate-500 hover:bg-red-50 hover:text-red-700 disabled:opacity-50"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    <p className="mt-1 whitespace-pre-wrap text-sm text-slate-800">
                      {entrada.texto}
                    </p>
                    {entrada.fotos.length ? (
                      <div className="mt-2 flex flex-wrap gap-2">
                        {entrada.fotos.map((foto) => (
                          <Miniatura key={foto.id} adjunto={foto} />
                        ))}
                      </div>
                    ) : null}
                  </article>
                ))}
            </div>
          </section>
        ))
      )}

      {abierto ? (
        <Modal
          titulo="Nueva entrada del diario"
          descripcion="Entrada ligera de obra. Puedes escribir, dictar y adjuntar fotos; el autor y la fecha se registran solos."
          onClose={cerrarFormulario}
          tamano="lg"
        >
          <form onSubmit={enviar} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-3">
              <label>
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Expediente
                </span>
                <select
                  value={expedienteId}
                  onChange={(evento) => setExpedienteId(evento.target.value)}
                  className={clase}
                >
                  <option value="">— sin expediente —</option>
                  {opciones.map((opcion) => (
                    <option key={opcion.valor} value={opcion.valor}>
                      {opcion.etiqueta}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Tipo
                </span>
                <select
                  value={tipo}
                  onChange={(evento) => setTipo(evento.target.value)}
                  className={clase}
                >
                  {TIPOS.map((valor) => (
                    <option key={valor} value={valor}>
                      {valor.charAt(0).toUpperCase() + valor.slice(1)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span className="mb-1 block text-sm font-medium text-slate-700">
                  Fotos (hasta {MAX_FOTOS})
                </span>
                <input
                  ref={entradaFotosRef}
                  type="file"
                  accept="image/*"
                  capture="environment"
                  multiple
                  onChange={elegirFotos}
                  className="w-full text-sm text-slate-600"
                />
              </label>
            </div>

            <label>
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Qué ha pasado
              </span>
              <textarea
                value={texto}
                required
                rows={4}
                autoFocus
                placeholder="p. ej. visité la obra, el fontanero no vino, cubierta al 80%"
                onChange={(evento) => {
                  setTexto(evento.target.value);
                  textoRef.current = evento.target.value;
                }}
                className={clase}
              />
            </label>

            <div className="flex flex-wrap items-center gap-3">
              <button
                ref={botonGuardarRef}
                type="submit"
                disabled={crear.isPending}
                className="rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {crear.isPending ? "Guardando..." : "Añadir"}
              </button>
              <button
                type="button"
                onClick={alternarDictado}
                aria-label="Dictar la entrada"
                aria-pressed={escuchando}
                title="Dictar: «visita, cubierta al 80%… y guardar»"
                className={
                  "inline-flex items-center gap-2 rounded-md border px-3 py-2 text-sm font-medium " +
                  (escuchando
                    ? "border-red-300 bg-red-50 text-red-700"
                    : "border-slate-200 text-slate-700 hover:bg-slate-50")
                }
              >
                <Mic className="h-4 w-4" />
                {escuchando ? "Escuchando…" : "Dictar"}
              </button>
              <button
                type="button"
                onClick={cerrarFormulario}
                className="rounded-md border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancelar
              </button>
              {archivos.length ? (
                <span className="text-xs text-slate-500">
                  {archivos.length} foto(s) seleccionada(s)
                </span>
              ) : null}
            </div>

            {aviso ? (
              <p role="status" className="text-sm text-slate-600">
                {aviso}
              </p>
            ) : null}
          </form>
        </Modal>
      ) : null}
    </div>
  );
}
