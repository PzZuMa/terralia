import { Boxes, RefreshCw, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import {
  comentarBcf,
  crearProyectoBcf,
  crearTopicBcf,
  estadoBcf,
  listarModelosBcf,
  medicionesBcf,
  subirModeloBcf,
  topicsBcf,
} from "@/api/bcf";
import { mensajeError } from "@/api/errores";
import type { ModeloBcf } from "@/types/bcf";
import type { PartidaImportada } from "@/types/mesa";

const MENSAJES: Record<string, string> = {
  BCF_NO_CONFIGURADO:
    "BCF no configurado: obra-bcf-core es un sidecar opcional (503 BCF_NO_CONFIGURADO). El resto de la mesa sigue funcionando.",
  BCF_NO_DISPONIBLE:
    "El sidecar BIM no responde ahora mismo (503 BCF_NO_DISPONIBLE).",
  PROYECTO_NO_EXISTE: "El proyecto no existe o no es de tu asiento.",
  MODELO_NO_ENCONTRADO: "El modelo no está registrado para tu asiento.",
  RUTA_BCF_INVALIDA: "El sidecar rechazó la ruta de coordinación.",
};

interface PanelBcfProps {
  proyectoId: string | null;
  proyectoNombre: string | null;
  onVolumenes: (partidas: PartidaImportada[]) => void;
}

function textoError(fallo: unknown): string {
  const codigo = mensajeError(fallo);
  return MENSAJES[codigo] ?? `Coordinación BCF: ${codigo}`;
}

function descripcionModelo(modelo: ModeloBcf): string {
  const nombre = modelo.name || modelo.nombre || "modelo";
  const version = modelo.version ? ` v${modelo.version}` : "";
  return `${modelo.model_id} · ${modelo.schema ?? "?"} · ${
    modelo.element_count ?? 0
  } elementos · ${nombre}${version}`;
}

/**
 * Coordinación BIM/BCF: estado del sidecar, subida de IFC, modelos propios,
 * QTO → Mediciones y topics/comentarios. Si el sidecar no está configurado,
 * todo el panel muestra el 503 y no simula nada.
 */
export function PanelBcf({ proyectoId, proyectoNombre, onVolumenes }: PanelBcfProps) {
  const navegar = useNavigate();
  const clienteConsultas = useQueryClient();
  const entrada = useRef<HTMLInputElement>(null);
  const [seleccion, setSeleccion] = useState("");
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [trabajando, setTrabajando] = useState(false);
  const [comprobar, setComprobar] = useState(false);
  const [topicTitulo, setTopicTitulo] = useState("");
  const [topicSeleccionado, setTopicSeleccionado] = useState("");
  const [comentario, setComentario] = useState("");

  // El sidecar es opcional y externo: no se consulta al montar /oficina/mesa
  // (evita un 503 de red en cada visita). La comprobación se hace al pulsar
  // «Comprobar» o «Ver en 3D».
  const estado = useQuery({
    queryKey: ["bcf-estado"],
    queryFn: estadoBcf,
    enabled: comprobar,
    retry: false,
  });
  const modelos = useQuery({
    queryKey: ["bcf-modelos"],
    queryFn: listarModelosBcf,
    enabled: estado.isSuccess,
    retry: false,
  });
  const topics = useQuery({
    queryKey: ["bcf-topics", proyectoId],
    queryFn: () => topicsBcf(proyectoId!),
    enabled: estado.isSuccess && Boolean(proyectoId),
    retry: false,
  });

  const listaModelos = modelos.data ?? [];
  const seleccionModelo = listaModelos.some(
    (modelo) => modelo.model_id === seleccion,
  )
    ? seleccion
    : (listaModelos[0]?.model_id ?? "");
  const listaTopics = topics.data ?? [];
  const topicActivo = listaTopics.some((topic) => topic.guid === topicSeleccionado)
    ? topicSeleccionado
    : (listaTopics[0]?.guid ?? "");

  const configurado = estado.isSuccess;
  const estadoTexto = !comprobar
    ? "Sidecar BCF sin comprobar (opcional)."
    : estado.isLoading
      ? "Comprobando sidecar…"
      : estado.isError
        ? textoError(estado.error)
        : `obra-bcf-core activo${estado.data?.topics != null ? ` · ${estado.data.topics} incidencias` : ""}`;
  // El 503 de la comprobación se muestra también como mensaje de la acción,
  // sin lanzar una segunda petición.
  const mensajeVisible =
    mensaje ?? (estado.isError ? textoError(estado.error) : null);

  const subir = async (evento: React.ChangeEvent<HTMLInputElement>) => {
    const fichero = evento.target.files?.[0];
    if (!fichero) {
      return;
    }
    setMensaje(null);
    setTrabajando(true);
    try {
      const modelo = await subirModeloBcf(fichero, fichero.name);
      setSeleccion(modelo.model_id);
      await clienteConsultas.invalidateQueries({ queryKey: ["bcf-modelos"] });
      setMensaje(`Modelo subido al sidecar: ${modelo.model_id}.`);
    } catch (fallo) {
      setMensaje(textoError(fallo));
    } finally {
      setTrabajando(false);
      if (entrada.current) {
        entrada.current.value = "";
      }
    }
  };

  const importarQto = async () => {
    if (!seleccionModelo) {
      setMensaje("Sube o elige primero un modelo IFC.");
      return;
    }
    setMensaje(null);
    setTrabajando(true);
    try {
      const resultado = await medicionesBcf(seleccionModelo);
      onVolumenes(
        resultado.items.map((item) => ({
          etiqueta: item.etiqueta,
          cantidad: item.cantidad,
          unidad: item.unidad,
          ref: item.ref,
          origen: "ifc",
        })),
      );
      setMensaje(
        `${resultado.items.length} partida(s) QTO con cantidad y unidad del servidor` +
          (resultado.saltadas
            ? ` · ${resultado.saltadas} sin cantidad medible`
            : "") +
          ". Precio 0: ponlo tú.",
      );
    } catch (fallo) {
      setMensaje(textoError(fallo));
    } finally {
      setTrabajando(false);
    }
  };

  const verEn3D = () => {
    if (!configurado) {
      if (estado.isError) {
        setMensaje(textoError(estado.error));
        return;
      }
      // Primera pulsación: comprueba el sidecar. Si responde, la siguiente
      // abre el visor con el modelo elegido.
      setMensaje(null);
      setComprobar(true);
      return;
    }
    if (!seleccionModelo) {
      setMensaje("Sube o elige primero un modelo IFC.");
      return;
    }
    const obra = proyectoId ? `&obra=${encodeURIComponent(proyectoId)}` : "";
    navegar(
      `/oficina/visor-bcf?modelo=${encodeURIComponent(seleccionModelo)}${obra}`,
    );
  };

  const crearIncidencia = async () => {
    if (!proyectoId) {
      setMensaje("Abre un proyecto para registrar la incidencia contra su obra.");
      return;
    }
    if (!topicTitulo.trim()) {
      setMensaje("Escribe un título para la incidencia.");
      return;
    }
    setTrabajando(true);
    setMensaje(null);
    try {
      try {
        await crearProyectoBcf(proyectoId, proyectoNombre || "Obra");
      } catch {
        // Ya existe (409) o lo crea el servidor de forma implícita.
      }
      const topic = await crearTopicBcf(proyectoId, {
        title: topicTitulo.trim(),
        ifc_model_id: seleccionModelo || undefined,
        creation_author: "panel-bcf",
      });
      setTopicTitulo("");
      setTopicSeleccionado(topic.guid);
      await clienteConsultas.invalidateQueries({
        queryKey: ["bcf-topics", proyectoId],
      });
      setMensaje(`Incidencia creada: ${topic.guid}.`);
    } catch (fallo) {
      setMensaje(textoError(fallo));
    } finally {
      setTrabajando(false);
    }
  };

  const enviarComentario = async () => {
    if (!proyectoId || !topicActivo || !comentario.trim()) {
      setMensaje("Elige una incidencia y escribe un comentario.");
      return;
    }
    setTrabajando(true);
    setMensaje(null);
    try {
      await comentarBcf(
        proyectoId,
        topicActivo,
        "panel-bcf",
        comentario.trim(),
      );
      setComentario("");
      await clienteConsultas.invalidateQueries({
        queryKey: ["bcf-topics", proyectoId],
      });
      setMensaje("Comentario añadido a la incidencia.");
    } catch (fallo) {
      setMensaje(textoError(fallo));
    } finally {
      setTrabajando(false);
    }
  };

  return (
    <section
      data-testid="panel-bcf"
      className="rounded-lg border border-slate-200 bg-white p-4"
    >
      <h2 className="inline-flex items-center gap-2 text-sm font-semibold text-slate-950">
        <Boxes className="h-4 w-4" />
        Coordinación BIM / BCF
      </h2>
      <p
        data-testid="bcf-estado"
        className={`mt-1 text-xs ${
          configurado ? "text-emerald-800" : "text-slate-500"
        }`}
      >
        {estadoTexto}
      </p>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <label
          htmlFor="bcf-archivo"
          className={`inline-flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 text-xs font-medium text-white ${
            configurado
              ? "bg-slate-900 hover:bg-slate-800"
              : "cursor-not-allowed bg-slate-400"
          }`}
        >
          <Upload className="h-3.5 w-3.5" />
          Subir IFC al sidecar
          <input
            ref={entrada}
            id="bcf-archivo"
            data-testid="bcf-archivo"
            type="file"
            accept=".ifc,.IFC"
            className="hidden"
            disabled={!configurado || trabajando}
            onChange={(evento) => void subir(evento)}
          />
        </label>
        <button
          type="button"
          data-testid="bcf-ver-3d"
          onClick={verEn3D}
          className="rounded-md border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          Ver en 3D
        </button>
        <button
          type="button"
          data-testid="bcf-qto"
          onClick={() => void importarQto()}
          disabled={!configurado || !seleccionModelo || trabajando}
          className="rounded-md border border-slate-300 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
        >
          QTO → Mediciones
        </button>
        <button
          type="button"
          data-testid="bcf-comprobar"
          onClick={() => {
            setComprobar(true);
            if (comprobar) {
              void estado.refetch();
            }
          }}
          className="inline-flex items-center gap-1 rounded-md border border-slate-300 p-2 text-slate-600 hover:bg-slate-50"
          title="Comprobar el sidecar"
        >
          <RefreshCw className="h-3.5 w-3.5" />
        </button>
      </div>

      {mensajeVisible && (
        <p
          role="status"
          data-testid="bcf-mensaje"
          className="mt-2 text-xs text-slate-700"
        >
          {mensajeVisible}
        </p>
      )}

      {configurado && (
        <div className="mt-3 space-y-3 text-xs">
          <div>
            <p className="font-medium text-slate-700">Modelos propios</p>
            {modelos.isLoading && <p className="text-slate-500">Cargando…</p>}
            {modelos.isError && (
              <p className="text-red-800">{textoError(modelos.error)}</p>
            )}
            {modelos.data?.length === 0 && (
              <p className="text-slate-500">
                No hay modelos subidos por este asiento.
              </p>
            )}
            <div data-testid="bcf-modelos" className="mt-1 space-y-1">
              {(modelos.data ?? []).map((modelo) => (
                <label
                  key={modelo.model_id}
                  className="flex cursor-pointer items-center gap-2 text-slate-700"
                >
                  <input
                    type="radio"
                    name="bcf-modelo"
                    checked={seleccionModelo === modelo.model_id}
                    onChange={() => setSeleccion(modelo.model_id)}
                  />
                  <span>{descripcionModelo(modelo)}</span>
                </label>
              ))}
            </div>
          </div>

          <div>
            <p className="font-medium text-slate-700">
              Incidencias {proyectoId ? "de la obra abierta" : "(abre un proyecto)"}
            </p>
            {!proyectoId && (
              <p className="text-slate-500">
                Las incidencias se registran dentro de un proyecto de la mesa.
              </p>
            )}
            {proyectoId && topics.isError && (
              <p className="text-red-800">{textoError(topics.error)}</p>
            )}
            <div data-testid="bcf-topics" className="mt-1 space-y-1">
              {(topics.data ?? []).map((topic) => (
                <button
                  key={topic.guid}
                  type="button"
                  onClick={() => setTopicSeleccionado(topic.guid)}
                  className={`block w-full rounded border px-2 py-1 text-left ${
                    topicActivo === topic.guid
                      ? "border-slate-900 bg-slate-50"
                      : "border-slate-200"
                  }`}
                >
                  {topic.title || topic.guid} ·{" "}
                  {topic.topic_status || "Open"}
                </button>
              ))}
            </div>
            {proyectoId && (
              <div className="mt-2 space-y-2">
                <div className="flex gap-2">
                  <input
                    aria-label="Título de la incidencia"
                    value={topicTitulo}
                    onChange={(evento) => setTopicTitulo(evento.target.value)}
                    placeholder="Título de la incidencia"
                    className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1"
                  />
                  <button
                    type="button"
                    data-testid="bcf-crear-topic"
                    onClick={() => void crearIncidencia()}
                    disabled={trabajando}
                    className="rounded bg-slate-900 px-2 py-1 font-medium text-white disabled:opacity-50"
                  >
                    Crear
                  </button>
                </div>
                {topicActivo && (
                  <div className="flex gap-2">
                    <input
                      aria-label="Comentario BCF"
                      value={comentario}
                      onChange={(evento) => setComentario(evento.target.value)}
                      placeholder={`Comentar ${topicActivo}`}
                      className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1"
                    />
                    <button
                      type="button"
                      data-testid="bcf-comentar"
                      onClick={() => void enviarComentario()}
                      disabled={trabajando}
                      className="rounded border border-slate-300 px-2 py-1 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                      Comentar
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
          <p className="text-[11px] text-slate-500">
            El IFC original no se descarga al cliente: el visor pide solo la
            geometría triangular al sidecar. Sin sidecar no se dibuja nada.
          </p>
        </div>
      )}
    </section>
  );
}
