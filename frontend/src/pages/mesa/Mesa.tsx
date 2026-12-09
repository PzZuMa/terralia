import { useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import * as pdfjsLib from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";
import {
  ArrowLeft,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Download,
  FileText,
  FolderOpen,
  MessageSquare,
  Pencil,
  PencilRuler,
  Plus,
  Printer,
  Redo2,
  Save,
  Trash2,
  Undo2,
  Upload,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import {
  abrirProyecto,
  borrarProyecto,
  calibrarEscala,
  crearProyecto,
  descargarPlano,
  guardarProyecto,
  listarProyectos,
  pedirSugerencia,
  subirPlano,
} from "@/api/mesa";
import {
  aplicarUnidadesDxf,
  estadoCad as consultarEstadoCad,
  geometriaDxf,
  subirDxf,
} from "@/api/cad";
import { mensajeError } from "@/api/errores";
import {
  exportarProyectoBc3,
  importarProyectoBc3,
} from "@/api/ex14";
import { crearDossierPdf, descargarDossierHtml } from "@/api/ex15";
import { Modal } from "@/components/Modal";
import { renderizar, type TransformacionDxf } from "@/lib/cad";
import { descargarBlob } from "@/lib/descargas";
import type { ElementoAutomedir } from "@/types/ia";
import type {
  GeometriaDxf,
  Herramienta,
  Medicion,
  PartidaImportada,
  Proyecto,
  ProyectoResumen,
  SeleccionImportacion,
  Sugerencia,
  TipoMedicion,
} from "@/types/mesa";

import { BannerSugerencia } from "./BannerSugerencia";
import { Lienzo } from "./Lienzo";
import { ModalCalibracion } from "./ModalCalibracion";
import { ModalMedicion } from "./ModalMedicion";
import { ModalProyecto } from "./ModalProyecto";
import { PanelAsistente } from "./PanelAsistente";
import { PanelAutomedir } from "./PanelAutomedir";
import { PanelBcf } from "./PanelBcf";
import { PanelCad } from "./PanelCad";
import { PanelFreecad } from "./PanelFreecad";
import { PanelIfc } from "./PanelIfc";
import { PanelProyectos } from "./PanelProyectos";

pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl;

const HERRAMIENTAS: { id: Herramienta; etiqueta: string }[] = [
  { id: "sel", etiqueta: "Seleccionar" },
  { id: "lon", etiqueta: "Longitud" },
  { id: "area", etiqueta: "Área" },
  { id: "rect", etiqueta: "Rectángulo" },
  { id: "recuento", etiqueta: "Recuento" },
  { id: "calibrar", etiqueta: "Calibrar" },
  { id: "pan", etiqueta: "Mover" },
];

const ETIQUETA_TIPO: Record<TipoMedicion, string> = {
  longitud: "Longitud",
  area: "Área",
  recuento: "Recuento",
  ifc: "IFC",
  bc3: "BC3",
};

const euros = new Intl.NumberFormat("es-ES", {
  style: "currency",
  currency: "EUR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatearPrecio(precio: number): string {
  return precio > 0 ? euros.format(precio) : "—";
}

const MENSAJES: Record<string, string> = {
  TIPO_NO_ADMITIDO:
    "Tipo de plano no admitido: usa PNG, JPG, WebP o PDF (el DXF es EX-11).",
  CONTENIDO_NO_COINCIDE:
    "El contenido del fichero no coincide con el tipo declarado.",
  PLANO_DEMASIADO_GRANDE: "El plano supera el límite de 25 MB.",
  PLANO_NO_EXISTE: "El plano no existe o no pertenece a tu asiento.",
  PROYECTO_NO_EXISTE: "El proyecto no existe o no pertenece a tu asiento.",
  HUMAN_GATE_CONFIRMACION: "Falta la confirmación humana del borrado.",
  MEDICION_INVALIDA: "Hay una medición con datos inválidos.",
  ESCALA_INVALIDA: "La escala indicada no es válida.",
  NO_ES_DXF: "El fichero no parece un DXF.",
  DWG_NO_SOPORTADO:
    "DWG no está soportado en este servidor: exporta a DXF desde tu CAD.",
  FICHERO_VACIO: "El fichero está vacío.",
  DXF_ILEGIBLE: "El DXF no se pudo leer.",
  DXF_DEMASIADO_GRANDE: "El DXF supera el límite de geometría.",
  DXF_VACIO: "El DXF no tiene geometría 2D en el espacio modelo.",
  DXF_NO_EXISTE: "El DXF no existe o no pertenece a tu asiento.",
  UNIDADES_INVALIDAS: "Unidad no admitida: usa mm, cm, m, in o ft.",
  BC3_INVALIDO: "El BC3 no se pudo leer.",
  BC3_DEMASIADO_GRANDE: "El BC3 supera el límite de 5 MB.",
};

function textoError(error: unknown): string {
  const codigo = mensajeError(error);
  if (MENSAJES[codigo]) {
    return MENSAJES[codigo];
  }
  if (codigo !== "No se pudo completar la operación.") {
    return codigo;
  }
  return error instanceof Error ? error.message : codigo;
}

function formatearEscala(escala: number, sistema: "m" | "ft"): string {
  const cm = escala * 100;
  const base =
    cm < 100
      ? `1 px = ${cm.toFixed(2)} cm`
      : `1 px = ${escala.toFixed(3)} m`;
  return sistema === "ft" ? `${base} (imperial)` : base;
}

function tipoDeFichero(nombre: string): string | null {
  const minusculas = nombre.toLowerCase();
  if (minusculas.endsWith(".png")) return "image/png";
  if (minusculas.endsWith(".jpg") || minusculas.endsWith(".jpeg")) {
    return "image/jpeg";
  }
  if (minusculas.endsWith(".webp")) return "image/webp";
  if (minusculas.endsWith(".pdf")) return "application/pdf";
  return null;
}

function numeroVisible(item: Medicion): string {
  if (item._local) {
    return "—";
  }
  return item.valor.toLocaleString("es-ES", { maximumFractionDigits: 2 });
}

export default function Mesa() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const { data: proyectos = [], isLoading } = useQuery({
    queryKey: ["mesa", "proyectos"],
    queryFn: listarProyectos,
  });
  const { data: estadoCad } = useQuery({
    queryKey: ["cad", "estado"],
    queryFn: consultarEstadoCad,
    staleTime: 60_000,
  });

  const [proyecto, setProyecto] = useState<Proyecto | null>(null);
  const [items, setItems] = useState<Medicion[]>([]);
  const [escala, setEscala] = useState<number | null>(null);
  const [sistema, setSistema] = useState<"m" | "ft">("m");
  const [pagina, setPagina] = useState(1);
  const [paginas, setPaginas] = useState(1);
  const [seleccion, setSeleccion] = useState<string | null>(null);
  const [herramienta, setHerramienta] = useState<Herramienta>("sel");
  const [imagen, setImagen] = useState<HTMLImageElement | HTMLCanvasElement | null>(
    null,
  );
  const [dimensiones, setDimensiones] = useState({ ancho: 1200, alto: 800 });
  const [sugerencia, setSugerencia] = useState<Sugerencia | null>(null);
  const [calibracionPx, setCalibracionPx] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [sucio, setSucio] = useState(false);
  const [creando, setCreando] = useState(false);
  const [estadoPlano, setEstadoPlano] = useState("Sin plano");
  const [mensajeBc3, setMensajeBc3] = useState<string | null>(null);
  const [importandoBc3, setImportandoBc3] = useState(false);
  const [mensajePdf, setMensajePdf] = useState<string | null>(null);
  const [generandoPdf, setGenerandoPdf] = useState(false);
  const [version, setVersion] = useState(0);
  const [geometria, setGeometria] = useState<GeometriaDxf | null>(null);
  const [ocultas, setOcultas] = useState<Set<number>>(new Set());
  const [transformacionDxf, setTransformacionDxf] =
    useState<TransformacionDxf | null>(null);
  const [proyectosAbierto, setProyectosAbierto] = useState(false);
  const [modalProyecto, setModalProyecto] = useState(false);
  const [proyectoABorrar, setProyectoABorrar] =
    useState<ProyectoResumen | null>(null);
  const [borrando, setBorrando] = useState(false);
  const [errorBorrado, setErrorBorrado] = useState<string | null>(null);
  const [medicionEditando, setMedicionEditando] = useState<Medicion | null>(
    null,
  );
  const [asistenteAbierto, setAsistenteAbierto] = useState(false);

  const itemsRef = useRef<Medicion[]>([]);
  const datosRef = useRef<{
    proyecto: Proyecto | null;
    items: Medicion[];
    escala: number | null;
    sistema: "m" | "ft";
    pagina: number;
  }>({ proyecto: null, items: [], escala: null, sistema: "m", pagina: 1 });
  const revisionRef = useRef(0);
  const undoRef = useRef<string[]>([]);
  const redoRef = useRef<string[]>([]);
  const colaRef = useRef<Promise<boolean>>(Promise.resolve(true));
  const proyectoId = proyecto?.id ?? null;
  const proyectoRef = useRef<Proyecto | null>(proyecto);

  useEffect(() => {
    proyectoRef.current = proyecto;
  }, [proyecto]);

  useEffect(() => {
    itemsRef.current = items;
    datosRef.current = { proyecto, items, escala, sistema, pagina };
  }, [proyecto, items, escala, sistema, pagina]);

  const marcarCambio = useCallback(() => {
    revisionRef.current += 1;
    setSucio(true);
  }, []);

  const aplicarItems = useCallback(
    (nuevos: Medicion[], apilarUndo = true) => {
      if (apilarUndo) {
        undoRef.current.push(JSON.stringify(itemsRef.current));
        if (undoRef.current.length > 60) {
          undoRef.current.shift();
        }
        redoRef.current = [];
      }
      setItems(nuevos);
      marcarCambio();
    },
    [marcarCambio],
  );

  const guardar = useCallback(
    (silencioso = false, itemsOverride?: Medicion[]) => {
      const tarea = async (): Promise<boolean> => {
        const datos = datosRef.current;
        if (!datos.proyecto) {
          return false;
        }
        const revision = revisionRef.current;
        const itemsAGuardar = itemsOverride ?? datos.items;
        try {
          const respuesta = await guardarProyecto(datos.proyecto.id, {
            nombre: datos.proyecto.nombre,
            escala: datos.escala,
            sistema: datos.sistema,
            pagina: datos.pagina,
            zona: datos.proyecto.zona,
            comprobaciones: datos.proyecto.comprobaciones,
            conversacion: datos.proyecto.conversacion,
            coordinaciones: datos.proyecto.coordinaciones,
            items: itemsAGuardar,
          });
          if (revisionRef.current === revision) {
            setItems(respuesta.items);
            datosRef.current = { ...datosRef.current, items: respuesta.items };
            setProyecto((actual) =>
              actual
                ? {
                    ...actual,
                    items: respuesta.items,
                    actualizadoEn: respuesta.actualizadoEn,
                  }
                : actual,
            );
            setSucio(false);
          }
          void queryClient.invalidateQueries({ queryKey: ["mesa", "proyectos"] });
          if (!silencioso) {
            setAviso("Proyecto guardado.");
          }
          return true;
        } catch (fallo) {
          setError(textoError(fallo));
          return false;
        }
      };
      colaRef.current = colaRef.current.then(tarea, tarea);
      return colaRef.current;
    },
    [queryClient],
  );

  const limpiarPlano = useCallback(() => {
    setImagen(null);
    setDimensiones({ ancho: 1200, alto: 800 });
    setPaginas(1);
    setEstadoPlano("Sin plano");
    setGeometria(null);
    setOcultas(new Set());
    setTransformacionDxf(null);
  }, []);

  const cargarProyecto = useCallback(
    (nuevo: Proyecto) => {
      setProyecto(nuevo);
      setItems(nuevo.items);
      setEscala(nuevo.escala);
      setSistema(nuevo.sistema);
      setPagina(nuevo.pagina || 1);
      setSeleccion(null);
      setHerramienta("sel");
      setSugerencia(null);
      setError(null);
      setAviso(null);
      setMensajeBc3(null);
      setSucio(false);
      undoRef.current = [];
      redoRef.current = [];
      revisionRef.current = 0;
      if (nuevo.plano?.tipo !== "application/dxf") {
        setGeometria(null);
        setOcultas(new Set());
        setTransformacionDxf(null);
      }
      if (!nuevo.plano) {
        limpiarPlano();
      }
    },
    [limpiarPlano],
  );

  const abrir = useCallback(
    async (id: string) => {
      try {
        cargarProyecto(await abrirProyecto(id));
      } catch (fallo) {
        setError(textoError(fallo));
      }
    },
    [cargarProyecto],
  );

  const exportarBc3 = useCallback(async () => {
    if (!proyecto) {
      return;
    }
    try {
      const blob = await exportarProyectoBc3(proyecto.id);
      const base =
        (proyecto.nombre || "presupuesto")
          .replace(/[^\w.-]+/g, "_")
          .slice(0, 60) || "presupuesto";
      descargarBlob(blob, `${base}.bc3`);
      setMensajeBc3("BC3 descargado (FIEBDC-3).");
    } catch (fallo) {
      setError(textoError(fallo));
    }
  }, [proyecto]);

  const importarBc3 = useCallback(
    async (fichero: File) => {
      if (!proyecto) {
        return;
      }
      setImportandoBc3(true);
      setMensajeBc3(null);
      try {
        const resultado = await importarProyectoBc3(
          proyecto.id,
          await fichero.arrayBuffer(),
        );
        await abrir(proyecto.id);
        setMensajeBc3(
          `${resultado.n} partidas añadidas` +
            (resultado.omitidos
              ? ` (${resultado.omitidos} omitidas por referencia repetida)`
              : "") +
            ".",
        );
      } catch (fallo) {
        if (axios.isAxiosError(fallo)) {
          const datos = fallo.response?.data as
            | { linea?: number; motivo?: string }
            | undefined;
          if (datos?.motivo) {
            setError(
              `BC3 rechazado (línea ${datos.linea ?? "?"}): ${datos.motivo}`,
            );
            return;
          }
        }
        setError(textoError(fallo));
      } finally {
        setImportandoBc3(false);
      }
    },
    [abrir, proyecto],
  );

  const imprimirHtml = useCallback((html: string) => {
    document.querySelector('[data-testid="dossier-impresion"]')?.remove();
    const marco = document.createElement("iframe");
    marco.setAttribute("data-testid", "dossier-impresion");
    marco.setAttribute("aria-hidden", "true");
    marco.style.position = "fixed";
    marco.style.right = "0";
    marco.style.bottom = "0";
    marco.style.width = "0";
    marco.style.height = "0";
    marco.style.border = "0";
    document.body.appendChild(marco);
    const documento = marco.contentDocument;
    if (!documento) {
      setError("No se pudo preparar el dossier para imprimir.");
      return;
    }
    documento.open();
    documento.write(html);
    documento.close();
    window.setTimeout(() => {
      try {
        marco.contentWindow?.focus();
        marco.contentWindow?.print();
      } catch {
        // Algunos navegadores bloquean print() sin gesto directo; el dossier
        // queda igualmente cargado en el iframe.
      }
    }, 250);
  }, []);

  const abrirDossierImprimible = useCallback(
    async (mensaje?: string) => {
      if (!proyecto) {
        return;
      }
      if (mensaje) {
        setMensajePdf(mensaje);
      }
      try {
        const html = await descargarDossierHtml(proyecto.id);
        imprimirHtml(html);
        if (!mensaje) {
          setMensajePdf("Dossier imprimible preparado en el navegador.");
        }
      } catch (fallo) {
        setError(textoError(fallo));
      }
    },
    [imprimirHtml, proyecto],
  );

  const descargarDossier = useCallback(async () => {
    if (!proyecto) {
      return;
    }
    setGenerandoPdf(true);
    setMensajePdf(null);
    try {
      await guardar(true);
      const { blob, nombre } = await crearDossierPdf(proyecto.id);
      descargarBlob(blob, nombre);
      setMensajePdf(
        `Dossier PDF generado (${Math.round(blob.size / 1024)} KB).`,
      );
    } catch (fallo) {
      const estado = axios.isAxiosError(fallo)
        ? (fallo.response?.status ?? null)
        : null;
      if (estado === 501) {
        await abrirDossierImprimible(
          "El PDF no está configurado en el servidor. Se abre el dossier imprimible.",
        );
      } else if (estado === 503) {
        await abrirDossierImprimible(
          "El PDF no está disponible ahora mismo. Se abre el dossier imprimible.",
        );
      } else if (estado === 404) {
        setError("El proyecto no existe o no pertenece a tu asiento.");
      } else if (estado === 413) {
        setError("El dossier supera el límite de tamaño del servidor.");
      } else {
        setError(textoError(fallo));
      }
    } finally {
      setGenerandoPdf(false);
    }
  }, [abrirDossierImprimible, guardar, proyecto]);

  const imprimirDossier = useCallback(async () => {
    if (!proyecto) {
      return;
    }
    setMensajePdf("Preparando dossier imprimible…");
    await guardar(true);
    await abrirDossierImprimible();
  }, [abrirDossierImprimible, guardar, proyecto]);

  // Enlace directo opcional: /oficina/mesa#p=<id>.
  useEffect(() => {
    const coincidencia = /^#p=(.+)$/.exec(window.location.hash);
    if (!coincidencia) {
      return;
    }
    const temporizador = window.setTimeout(
      () => void abrir(coincidencia[1]),
      0,
    );
    return () => window.clearTimeout(temporizador);
  }, [abrir]);

  useEffect(() => {
    if (!proyecto || !sucio) {
      return;
    }
    const temporizador = window.setTimeout(() => void guardar(true), 1200);
    return () => window.clearTimeout(temporizador);
  }, [proyecto, sucio, items, escala, sistema, pagina, guardar]);

  useEffect(() => {
    if (!proyectoId) {
      return;
    }
    const temporizador = window.setTimeout(() => {
      pedirSugerencia(escala, sistema, itemsRef.current)
        .then(setSugerencia)
        .catch(() => undefined);
    }, 800);
    return () => window.clearTimeout(temporizador);
  }, [proyectoId, escala, sistema, items]);

  const archivoPlano = proyecto?.plano?.archivo ?? null;
  const tipoPlano = proyecto?.plano?.tipo ?? null;

  useEffect(() => {
    if (!archivoPlano || tipoPlano === "application/dxf") {
      return;
    }
    let cancelado = false;
    (async () => {
      await Promise.resolve();
      if (cancelado) {
        return;
      }
      setEstadoPlano("Cargando plano…");
      try {
        const blob = await descargarPlano(archivoPlano);
        if (tipoPlano === "application/pdf") {
          const datos = await blob.arrayBuffer();
          const documento = await pdfjsLib.getDocument({ data: datos }).promise;
          const total = documento.numPages;
          const numero = Math.min(Math.max(1, pagina), total);
          const page = await documento.getPage(numero);
          const viewport = page.getViewport({ scale: 2 });
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(viewport.width));
          canvas.height = Math.max(1, Math.round(viewport.height));
          await page.render({ canvas, viewport }).promise;
          if (!cancelado) {
            setImagen(canvas);
            setDimensiones({ ancho: canvas.width, alto: canvas.height });
            setPaginas(total);
            setEstadoPlano(`Plano PDF cargado (${numero}/${total})`);
          }
        } else {
          const url = URL.createObjectURL(blob);
          try {
            const img = new Image();
            await new Promise<void>((resolver, rechazar) => {
              img.onload = () => resolver();
              img.onerror = () => rechazar(new Error("imagen inválida"));
              img.src = url;
            });
            if (!cancelado) {
              setImagen(img);
              setDimensiones({
                ancho: img.naturalWidth,
                alto: img.naturalHeight,
              });
              setPaginas(1);
              setEstadoPlano("Plano cargado");
            }
          } finally {
            URL.revokeObjectURL(url);
          }
        }
      } catch {
        if (!cancelado) {
          setImagen(null);
          setDimensiones({ ancho: 1200, alto: 800 });
          setEstadoPlano("No se pudo cargar el plano");
          setError("No se pudo cargar el plano del proyecto.");
        }
      }
    })();
    return () => {
      cancelado = true;
    };
  }, [archivoPlano, tipoPlano, pagina]);

  // --- DXF: geometría vectorial con transformación determinista ----------
  useEffect(() => {
    if (!archivoPlano || tipoPlano !== "application/dxf") {
      return;
    }
    let cancelado = false;
    (async () => {
      setEstadoPlano("Cargando DXF…");
      try {
        const G = await geometriaDxf(archivoPlano);
        if (cancelado) {
          return;
        }
        const iniciales = new Set<number>();
        const { canvas, T } = renderizar(G, iniciales);
        setGeometria(G);
        setOcultas(iniciales);
        setTransformacionDxf(T);
        setImagen(canvas);
        setDimensiones({ ancho: canvas.width, alto: canvas.height });
        setPaginas(1);
        setEstadoPlano(
          `DXF cargado (${G.unidades.nombre ?? "sin unidades"})`,
        );
        const actual = proyectoRef.current;
        if (actual && actual.escala === null && T.metrosPorPx) {
          setEscala(T.metrosPorPx);
          setSistema(G.unidades.nombre === "ft" ? "ft" : "m");
          marcarCambio();
        }
      } catch {
        if (!cancelado) {
          setGeometria(null);
          setImagen(null);
          setEstadoPlano("No se pudo cargar el DXF");
          setError("No se pudo cargar el DXF del proyecto.");
        }
      }
    })();
    return () => {
      cancelado = true;
    };
  }, [archivoPlano, tipoPlano, proyectoId, marcarCambio]);

  const alternarCapa = useCallback(
    (indice: number) => {
      if (!geometria) {
        return;
      }
      const nuevo = new Set(ocultas);
      if (nuevo.has(indice)) {
        nuevo.delete(indice);
      } else {
        nuevo.add(indice);
      }
      const { canvas } = renderizar(geometria, nuevo);
      setOcultas(nuevo);
      setImagen(canvas);
      setDimensiones({ ancho: canvas.width, alto: canvas.height });
    },
    [geometria, ocultas],
  );

  const aplicarUnidades = useCallback(
    async (unidades: string) => {
      if (!archivoPlano) {
        return;
      }
      try {
        await aplicarUnidadesDxf(archivoPlano, unidades);
        const G = await geometriaDxf(archivoPlano);
        const { canvas, T } = renderizar(G, new Set());
        setGeometria(G);
        setOcultas(new Set());
        setTransformacionDxf(T);
        setImagen(canvas);
        setDimensiones({ ancho: canvas.width, alto: canvas.height });
        setEstadoPlano(`DXF cargado (${G.unidades.nombre ?? unidades})`);
        if (T.metrosPorPx) {
          setEscala(T.metrosPorPx);
          setSistema(G.unidades.nombre === "ft" ? "ft" : "m");
          marcarCambio();
        }
        setAviso(`Unidades: ${unidades}. Escala recalculada.`);
      } catch (fallo) {
        setError(textoError(fallo));
      }
    },
    [archivoPlano, marcarCambio],
  );

  const deshacer = useCallback(() => {
    const anterior = undoRef.current.pop();
    if (!anterior) {
      return;
    }
    redoRef.current.push(JSON.stringify(itemsRef.current));
    setItems(JSON.parse(anterior) as Medicion[]);
    setSeleccion(null);
    marcarCambio();
  }, [marcarCambio]);

  const rehacer = useCallback(() => {
    const siguiente = redoRef.current.pop();
    if (!siguiente) {
      return;
    }
    undoRef.current.push(JSON.stringify(itemsRef.current));
    setItems(JSON.parse(siguiente) as Medicion[]);
    setSeleccion(null);
    marcarCambio();
  }, [marcarCambio]);

  useEffect(() => {
    const alPulsar = (evento: KeyboardEvent) => {
      const destino = evento.target as HTMLElement | null;
      const conModificador = evento.ctrlKey || evento.metaKey;
      const tecla = evento.key.toLowerCase();
      if (conModificador && tecla === "s") {
        if (proyectoRef.current) {
          evento.preventDefault();
          void guardar(false);
        }
        return;
      }
      if (/INPUT|SELECT|TEXTAREA/.test(destino?.tagName ?? "")) {
        return;
      }
      if (conModificador && tecla === "z") {
        evento.preventDefault();
        if (evento.shiftKey) {
          rehacer();
        } else {
          deshacer();
        }
      }
      if (conModificador && tecla === "y") {
        evento.preventDefault();
        rehacer();
      }
    };
    window.addEventListener("keydown", alPulsar);
    return () => window.removeEventListener("keydown", alPulsar);
  }, [deshacer, guardar, rehacer]);

  const crearMedicion = useCallback(
    (
      tipo: TipoMedicion,
      puntos: Medicion["puntos"],
      extra: Partial<Medicion> = {},
    ): Medicion => {
      const etiquetaBase = {
        longitud: "Medida",
        area: "Área",
        recuento: "Recuento",
        ifc: "Partida",
        bc3: "Partida BC3",
      }[tipo];
      const cuantos = itemsRef.current.filter((item) => item.tipo === tipo).length + 1;
      return {
        id: crypto.randomUUID(),
        tipo,
        etiqueta: `${etiquetaBase} ${cuantos}`,
        puntos,
        precio: 0,
        desperdicio: 0,
        origen: "manual",
        confianza: null,
        creadoEn: new Date().toISOString(),
        pagina,
        valor: 0,
        unidad: "",
        _local: true,
        ...extra,
      };
    },
    [pagina],
  );

  const aplicarAutomedicion = useCallback(
    async (elementos: ElementoAutomedir[]) => {
      const nuevas = elementos.map((elemento) =>
        crearMedicion(
          elemento.tipo,
          elemento.poligono.map(([x, y]) => ({
            x: (x / 1000) * dimensiones.ancho,
            y: (y / 1000) * dimensiones.alto,
          })),
          {
            etiqueta: elemento.etiqueta,
            origen: "ia",
            confianza: elemento.confianza,
          },
        ),
      );
      const todos = [...itemsRef.current, ...nuevas];
      datosRef.current = { ...datosRef.current, items: todos };
      aplicarItems(todos);
      const guardado = await guardar(true, todos);
      if (!guardado) {
        throw new Error("No se pudo guardar la medición en el proyecto.");
      }
    },
    [aplicarItems, crearMedicion, dimensiones.alto, dimensiones.ancho, guardar],
  );

  const importarDxf = useCallback(
    (seleccionImportar: SeleccionImportacion) => {
      if (!geometria || !transformacionDxf || !archivoPlano) {
        return;
      }
      const existentes = new Set(
        itemsRef.current
          .map((item) => item.ref)
          .filter((ref): ref is string => Boolean(ref)),
      );
      const nuevos: Medicion[] = [];
      let omitidos = 0;
      const anadir = (item: Medicion) => {
        if (item.ref && existentes.has(item.ref)) {
          omitidos += 1;
          return;
        }
        if (item.ref) {
          existentes.add(item.ref);
        }
        nuevos.push(item);
      };

      for (const capaIndice of seleccionImportar.recintos) {
        for (const recinto of geometria.recintos.filter(
          (elemento) => elemento.capa === capaIndice,
        )) {
          anadir(
            crearMedicion(
              "area",
              recinto.puntos.map(([x, y]) => transformacionDxf.aMundo(x, y)),
              {
                etiqueta:
                  recinto.etiqueta ||
                  `${geometria.capas[capaIndice].nombre} ${recinto.id}`,
                origen: "dxf",
                ref: `${archivoPlano}#${recinto.id}`,
              },
            ),
          );
        }
      }

      for (const capaIndice of seleccionImportar.longitudes) {
        const capa = geometria.capas[capaIndice];
        if (capa.longitudAbiertaM === null) {
          continue;
        }
        // Decisión: la longitud abierta de una capa se importa como partida
        // IFC con la cantidad que calcula el servidor; no hay una sola
        // polilínea que dibujar y el cliente no recalcula la longitud.
        anadir(
          crearMedicion("ifc", [], {
            etiqueta: `Longitud capa ${capa.nombre}`,
            origen: "dxf",
            ref: `${archivoPlano}#lin:${capa.nombre}`,
            cantidad: capa.longitudAbiertaM,
            unidad: "m",
          }),
        );
      }

      for (const capaIndice of seleccionImportar.bloques) {
        const capa = geometria.capas[capaIndice];
        for (const bloque of geometria.bloques.filter(
          (elemento) => elemento.capa === capaIndice,
        )) {
          anadir(
            crearMedicion(
              "recuento",
              bloque.puntos.map(([x, y]) => transformacionDxf.aMundo(x, y)),
              {
                etiqueta: bloque.nombre,
                origen: "dxf",
                ref: `${archivoPlano}#blk:${capa.nombre}:${bloque.nombre}`,
              },
            ),
          );
        }
      }

      if (nuevos.length) {
        aplicarItems([...itemsRef.current, ...nuevos]);
      }
      setAviso(
        `${nuevos.length} partidas importadas${
          omitidos ? ` · ${omitidos} ya existían` : ""
        }.`,
      );
    },
    [
      aplicarItems,
      archivoPlano,
      crearMedicion,
      geometria,
      transformacionDxf,
    ],
  );

  const agregarVolumenes = useCallback(
    (partidas: PartidaImportada[]) => {
      const existentes = new Set(
        itemsRef.current
          .map((item) => item.ref)
          .filter((ref): ref is string => Boolean(ref)),
      );
      const nuevos = partidas
        .filter((partida) => !existentes.has(partida.ref))
        .map((partida) =>
          crearMedicion("ifc", [], {
            etiqueta: partida.etiqueta,
            origen: partida.origen ?? "freecad",
            ref: partida.ref,
            cantidad: partida.cantidad,
            unidad: partida.unidad,
          }),
        );
      if (nuevos.length) {
        aplicarItems([...itemsRef.current, ...nuevos]);
      }
      setAviso(
        nuevos.length
          ? `${nuevos.length} partidas añadidas (precio 0).`
          : "Las partidas de este modelo ya estaban importadas.",
      );
    },
    [aplicarItems, crearMedicion],
  );

  const refsImportadas = useMemo(
    () =>
      new Set(
        items
          .map((item) => item.ref)
          .filter((ref): ref is string => Boolean(ref)),
      ),
    [items],
  );

  const alPunto = useCallback(
    (tipo: "lon" | "area" | "recuento", punto: { x: number; y: number }) => {
      if (tipo !== "recuento") {
        return;
      }
      const actuales = itemsRef.current;
      const ultimo = actuales[actuales.length - 1];
      if (ultimo?._recuentoActivo) {
        aplicarItems([
          ...actuales.slice(0, -1),
          { ...ultimo, puntos: [...ultimo.puntos, punto], _local: true },
        ]);
      } else {
        aplicarItems([
          ...actuales,
          crearMedicion("recuento", [punto], { _recuentoActivo: true }),
        ]);
      }
    },
    [aplicarItems, crearMedicion],
  );

  const alCerrar = useCallback(
    (tipo: "longitud" | "area", puntos: { x: number; y: number }[]) => {
      aplicarItems([...itemsRef.current, crearMedicion(tipo, puntos)]);
    },
    [aplicarItems, crearMedicion],
  );

  const alRect = useCallback(
    (puntos: { x: number; y: number }[]) => {
      aplicarItems([...itemsRef.current, crearMedicion("area", puntos)]);
    },
    [aplicarItems, crearMedicion],
  );

  const aplicarCalibracion = useCallback(
    async (valor: number, unidad: string) => {
      if (calibracionPx === null) {
        return;
      }
      const nueva = await calibrarEscala(calibracionPx, valor, unidad);
      setEscala(nueva);
      setSistema(unidad === "ft" ? "ft" : "m");
      setCalibracionPx(null);
      marcarCambio();
      setAviso(`Escala calibrada: ${formatearEscala(nueva, unidad === "ft" ? "ft" : "m")}.`);
    },
    [calibracionPx, marcarCambio],
  );

  const aplicarSugerencia = useCallback(() => {
    if (!sugerencia?.accion) {
      setSugerencia(null);
      return;
    }
    const accion = sugerencia.accion;
    const actuales = itemsRef.current;
    if (accion.calibrar) {
      setEscala(accion.calibrar);
      setSistema("m");
      marcarCambio();
    } else if (accion.completar && accion.completar.length >= 3) {
      aplicarItems([
        ...actuales,
        crearMedicion("area", accion.completar, {
          etiqueta: accion.etiqueta ?? "Hab.",
          origen: "sugerida",
        }),
      ]);
    } else if (accion.etiqueta && actuales.length) {
      aplicarItems([
        ...actuales.slice(0, -1),
        { ...actuales[actuales.length - 1], etiqueta: accion.etiqueta },
      ]);
    }
    setSugerencia(null);
  }, [aplicarItems, crearMedicion, marcarCambio, sugerencia]);

  const crear = useCallback(
    async (nombre: string, fichero: File | null): Promise<string | null> => {
      setCreando(true);
      setError(null);
      try {
        let referencia: { archivo: string } | undefined;
        if (fichero) {
          if (fichero.name.toLowerCase().endsWith(".dxf")) {
            const subido = await subirDxf(fichero, fichero.name);
            referencia = { archivo: subido.archivo };
          } else {
            const tipo = tipoDeFichero(fichero.name);
            if (!tipo) {
              throw new Error(
                "Formato no soportado: usa PNG, JPG, WebP, PDF o DXF.",
              );
            }
            const subido = await subirPlano(fichero, tipo, fichero.name);
            referencia = { archivo: subido.archivo };
          }
        }
        const nuevo = await crearProyecto(
          nombre || "Proyecto sin nombre",
          referencia,
        );
        cargarProyecto(nuevo);
        void queryClient.invalidateQueries({ queryKey: ["mesa", "proyectos"] });
        setModalProyecto(false);
        setProyectosAbierto(false);
        return null;
      } catch (fallo) {
        return textoError(fallo);
      } finally {
        setCreando(false);
      }
    },
    [cargarProyecto, queryClient],
  );

  const pedirBorrar = useCallback((resumen: ProyectoResumen) => {
    setErrorBorrado(null);
    setProyectoABorrar(resumen);
  }, []);

  const confirmarBorrado = useCallback(async () => {
    if (!proyectoABorrar) {
      return;
    }
    const resumen = proyectoABorrar;
    setBorrando(true);
    setErrorBorrado(null);
    try {
      await borrarProyecto(resumen.id, true);
      if (proyectoId === resumen.id) {
        setProyecto(null);
        setItems([]);
        setEscala(null);
        setSucio(false);
        setSugerencia(null);
        setAsistenteAbierto(false);
        limpiarPlano();
        undoRef.current = [];
        redoRef.current = [];
      }
      void queryClient.invalidateQueries({ queryKey: ["mesa", "proyectos"] });
      setProyectoABorrar(null);
      setAviso(`Proyecto «${resumen.nombre}» eliminado.`);
    } catch (fallo) {
      setErrorBorrado(textoError(fallo));
    } finally {
      setBorrando(false);
    }
  }, [limpiarPlano, proyectoABorrar, proyectoId, queryClient]);

  const eliminarMedicion = useCallback(
    (item: Medicion) => {
      const actuales = itemsRef.current;
      if (!actuales.some((actual) => actual.id === item.id)) {
        return;
      }
      aplicarItems(actuales.filter((actual) => actual.id !== item.id));
      setSeleccion(null);
      setAviso(
        `Medición «${item.etiqueta}» eliminada. Puedes deshacerla con Deshacer o Ctrl+Z.`,
      );
    },
    [aplicarItems],
  );

  const guardarMedicion = useCallback(
    async (cambios: {
      etiqueta: string;
      precio: number;
      desperdicio: number;
    }): Promise<string | null> => {
      const item = medicionEditando;
      if (!item) {
        return "No hay una medición abierta.";
      }
      const actualizados = itemsRef.current.map((actual) =>
        actual.id === item.id ? { ...actual, ...cambios } : actual,
      );
      aplicarItems(actualizados);
      const guardado = await guardar(true, actualizados);
      if (!guardado) {
        return "No se pudo guardar la medición. Revisa el aviso de error de la mesa.";
      }
      setMedicionEditando(null);
      setAviso(`Medición «${cambios.etiqueta}» actualizada.`);
      return null;
    },
    [aplicarItems, guardar, medicionEditando],
  );

  const cambiarHerramienta = (nueva: Herramienta) => {
    setItems((actual) =>
      actual.some((item) => item._recuentoActivo)
        ? actual.map((item) =>
            item._recuentoActivo ? { ...item, _recuentoActivo: false } : item,
          )
        : actual,
    );
    setHerramienta(nueva);
  };

  const cambiarNombre = (nombre: string) => {
    setProyecto((actual) => (actual ? { ...actual, nombre } : actual));
    marcarCambio();
  };

  const cambiarPagina = (nueva: number) => {
    const limitada = Math.min(Math.max(1, nueva), paginas);
    setPagina(limitada);
    setProyecto((actual) =>
      actual ? { ...actual, pagina: limitada } : actual,
    );
    setVersion((valor) => valor + 1);
    marcarCambio();
  };

  const volver = useCallback(() => {
    // Vuelve a la pantalla de la que se entró; si Mesa es la primera entrada
    // del historial (enlace directo), cae a la oficina.
    if (location.key !== "default") {
      navigate(-1);
    } else {
      navigate("/oficina");
    }
  }, [location.key, navigate]);

  const cerrarProyecto = useCallback(async () => {
    if (sucio) {
      const guardado = await guardar(true);
      if (!guardado) {
        return;
      }
    }
    setProyecto(null);
    setItems([]);
    setEscala(null);
    setSugerencia(null);
    setSeleccion(null);
    setMedicionEditando(null);
    setAsistenteAbierto(false);
    setSucio(false);
    limpiarPlano();
    undoRef.current = [];
    redoRef.current = [];
    revisionRef.current = 0;
  }, [guardar, limpiarPlano, sucio]);

  const itemsVisibles = useMemo(
    () =>
      items.filter(
        (item) =>
          item.tipo !== "ifc" &&
          item.tipo !== "bc3" &&
          (paginas <= 1 || (item.pagina || 1) === pagina),
      ),
    [items, pagina, paginas],
  );

  const contextoAsistente = useMemo(() => {
    const conteo = `${items.length} ${
      items.length === 1 ? "medición" : "mediciones"
    }`;
    const escalaTexto = escala
      ? formatearEscala(escala, sistema)
      : "escala sin calibrar";
    const paginasTexto = paginas > 1 ? ` · página ${pagina}/${paginas}` : "";
    return `${proyecto?.nombre ?? "Proyecto"} · ${conteo} · ${escalaTexto}${paginasTexto}`;
  }, [escala, items.length, pagina, paginas, proyecto, sistema]);

  return (
    <div className="relative flex h-dvh flex-col overflow-hidden bg-fondo">
      <header className="flex h-[52px] flex-none items-center gap-2 border-b border-borde bg-panel px-2 sm:gap-3 sm:px-4">
        <button
          type="button"
          onClick={volver}
          aria-label="Volver a la oficina"
          title="Volver a la oficina"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-md px-2 py-1.5 text-sm font-medium text-tinta-2 transition hover:bg-panel-2 hover:text-tinta"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span className="hidden sm:inline">Volver</span>
        </button>
        <div className="hidden h-6 w-px bg-borde sm:block" aria-hidden="true" />
        <div className="flex min-w-0 items-center gap-2">
          <span
            className="hidden h-6 w-6 shrink-0 items-center justify-center rounded-md bg-acento/15 text-acento-osc sm:flex"
            aria-hidden="true"
          >
            <PencilRuler className="h-3.5 w-3.5" />
          </span>
          <h1 className="truncate text-sm font-bold tracking-tight text-tinta">
            Mesa de obra
          </h1>
        </div>
        <span
          data-testid="estado-plano"
          className="hidden shrink-0 rounded-full bg-panel-2 px-2.5 py-1 text-[11px] font-medium text-tinta-2 md:inline-flex"
        >
          {estadoPlano}
        </span>

        <div className="flex-1" />

        {proyecto ? (
          <>
            <label htmlFor="mesa-nombre-abierto" className="sr-only">
              Nombre del proyecto abierto
            </label>
            <input
              id="mesa-nombre-abierto"
              title="Nombre del proyecto (editable)"
              className="w-[140px] min-w-0 rounded-md border border-transparent bg-transparent px-2 py-1 text-sm font-semibold text-tinta outline-none transition hover:border-borde focus:border-acento focus:bg-panel sm:w-[220px] md:w-[280px]"
              value={proyecto.nombre}
              onChange={(evento) => cambiarNombre(evento.target.value)}
            />
            <button
              type="button"
              onClick={() => void cerrarProyecto()}
              aria-label="Cerrar proyecto"
              title="Cerrar proyecto"
              className="rounded-md p-1.5 text-tinta-3 hover:bg-panel-2 hover:text-tinta"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
            {sucio ? (
              <span className="hidden shrink-0 text-[11px] font-medium text-amber-700 lg:inline">
                sin guardar
              </span>
            ) : null}
          </>
        ) : null}

        <button
          type="button"
          onClick={() => setProyectosAbierto(true)}
          aria-label="Abrir panel de proyectos"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-borde bg-panel-2 px-2.5 py-1.5 text-xs font-medium text-tinta-2 hover:border-acento/60 lg:hidden"
        >
          <FolderOpen className="h-4 w-4" aria-hidden="true" />
          <span className="hidden sm:inline">Proyectos</span>
        </button>
      </header>

      <div className="flex min-h-0 flex-1">
        {proyectosAbierto ? (
          <div
            aria-hidden="true"
            onClick={() => setProyectosAbierto(false)}
            className="fixed inset-0 z-30 bg-slate-950/40 lg:hidden"
          />
        ) : null}

        <div
          className={`fixed inset-y-0 left-0 z-40 w-[300px] flex-none overflow-y-auto border-r border-borde bg-panel p-3 shadow-xl transition-transform lg:static lg:z-auto lg:w-[276px] lg:translate-x-0 lg:shadow-none ${
            proyectosAbierto
              ? "visible translate-x-0"
              : "invisible -translate-x-full lg:visible"
          }`}
        >
          <div className="mb-2 flex items-center justify-between px-1 lg:hidden">
            <span className="text-[11px] font-bold uppercase tracking-[0.08em] text-tinta-3">
              Proyectos
            </span>
            <button
              type="button"
              onClick={() => setProyectosAbierto(false)}
              aria-label="Cerrar panel de proyectos"
              className="rounded-md p-1 text-tinta-2 hover:bg-panel-2"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
          <PanelProyectos
            proyectos={proyectos}
            cargando={isLoading}
            proyectoAbierto={proyecto?.id ?? null}
            onNuevo={() => setModalProyecto(true)}
            onAbrir={(id) => {
              setProyectosAbierto(false);
              void abrir(id);
            }}
            onBorrar={pedirBorrar}
          />
        </div>

        <main className="min-w-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-[1600px] space-y-4 p-3 sm:p-4 lg:p-5">
            {error && (
              <div
                role="alert"
                className="flex items-start justify-between gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900"
              >
                <span>{error}</span>
                <button
                  type="button"
                  onClick={() => setError(null)}
                  className="text-xs font-medium underline"
                >
                  Cerrar
                </button>
              </div>
            )}
            {aviso && (
              <div
                role="status"
                className="flex items-start justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900"
              >
                <span>{aviso}</span>
                <button
                  type="button"
                  onClick={() => setAviso(null)}
                  className="text-xs font-medium underline"
                >
                  Cerrar
                </button>
              </div>
            )}

            {!proyecto ? (
              <div className="flex min-h-[min(70dvh,640px)] flex-col items-center justify-center rounded-xl border border-dashed border-borde bg-panel/60 px-6 text-center">
                <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-acento/10 text-acento">
                  <PencilRuler className="h-6 w-6" />
                </span>
                <p className="mt-4 text-base font-semibold text-tinta">
                  Crea o abre un proyecto para empezar a medir
                </p>
                <p className="mt-1 max-w-sm text-xs leading-5 text-tinta-3">
                  El plano se descarga con la sesión y se sirve desde tu asiento;
                  puedes calibrar la escala y dibujar longitudes, áreas y
                  recuentos.
                </p>
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
                  <button
                    type="button"
                    onClick={() => setModalProyecto(true)}
                    className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800"
                  >
                    <Plus className="h-4 w-4" aria-hidden="true" />
                    Crear proyecto
                  </button>
                  <button
                    type="button"
                    onClick={() => setProyectosAbierto(true)}
                    className="inline-flex items-center gap-2 rounded-md border border-borde bg-panel px-3 py-2 text-xs font-medium text-tinta-2 hover:border-acento/60 lg:hidden"
                  >
                    <FolderOpen className="h-4 w-4" aria-hidden="true" />
                    Abrir proyectos
                  </button>
                </div>
              </div>
            ) : (
              <>
                <div className="rounded-xl border border-borde bg-panel p-3 shadow-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <div
                      role="group"
                      aria-label="Herramientas de dibujo"
                      className="flex flex-wrap items-center gap-1.5"
                    >
                      <span className="mr-1 text-[10px] font-bold uppercase tracking-[0.12em] text-tinta-3">
                        Dibujo
                      </span>
                      {HERRAMIENTAS.map((herramientaDisponible) => (
                        <button
                          key={herramientaDisponible.id}
                          type="button"
                          onClick={() =>
                            cambiarHerramienta(herramientaDisponible.id)
                          }
                          className={`rounded-md border px-2.5 py-2 text-xs font-medium ${
                            herramienta === herramientaDisponible.id
                              ? "border-slate-900 bg-slate-900 text-white"
                              : "border-slate-200 text-slate-700 hover:bg-slate-50"
                          }`}
                        >
                          {herramientaDisponible.etiqueta}
                        </button>
                      ))}
                    </div>

                    <span
                      className="mx-1 hidden h-6 w-px bg-borde sm:block"
                      aria-hidden="true"
                    />

                    <div
                      role="group"
                      aria-label="Historial de cambios"
                      className="flex items-center gap-1.5"
                    >
                      <button
                        type="button"
                        onClick={deshacer}
                        aria-label="Deshacer"
                        className="rounded-md border border-slate-200 p-2 text-slate-700 hover:bg-slate-50"
                        title="Deshacer (Ctrl+Z)"
                      >
                        <Undo2 className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        onClick={rehacer}
                        aria-label="Rehacer"
                        className="rounded-md border border-slate-200 p-2 text-slate-700 hover:bg-slate-50"
                        title="Rehacer (Ctrl+Shift+Z)"
                      >
                        <Redo2 className="h-4 w-4" />
                      </button>
                    </div>

                    <span
                      className="mx-1 hidden h-6 w-px bg-borde sm:block"
                      aria-hidden="true"
                    />

                    <div
                      role="group"
                      aria-label="Proyecto y exportación"
                      className="flex flex-wrap items-center gap-1.5"
                    >
                      <span className="mr-1 text-[10px] font-bold uppercase tracking-[0.12em] text-tinta-3">
                        Proyecto
                      </span>
                      <button
                        type="button"
                        onClick={() => void guardar(false)}
                        title="Guardar (Ctrl+S)"
                        className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800"
                      >
                        <Save className="h-4 w-4" />
                        Guardar
                      </button>
                      <button
                        type="button"
                        onClick={() => void exportarBc3()}
                        className="inline-flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <Download className="h-4 w-4" />
                        Exportar BC3
                      </button>
                      <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50">
                        <Upload className="h-4 w-4" />
                        {importandoBc3 ? "Importando…" : "Importar BC3"}
                        <input
                          data-testid="input-bc3"
                          type="file"
                          accept=".bc3"
                          className="hidden"
                          disabled={importandoBc3}
                          onChange={(evento) => {
                            const fichero = evento.target.files?.[0];
                            if (fichero) {
                              void importarBc3(fichero);
                            }
                            evento.target.value = "";
                          }}
                        />
                      </label>
                      <button
                        type="button"
                        data-testid="btn-dossier-pdf"
                        onClick={() => void descargarDossier()}
                        disabled={generandoPdf}
                        className="inline-flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                      >
                        <FileText className="h-4 w-4" />
                        {generandoPdf ? "Generando…" : "Dossier PDF"}
                      </button>
                      <button
                        type="button"
                        data-testid="btn-imprimir-dossier"
                        onClick={() => void imprimirDossier()}
                        className="inline-flex items-center gap-2 rounded-md border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <Printer className="h-4 w-4" />
                        Imprimir dossier
                      </button>
                    </div>

                    <span
                      className="mx-1 hidden h-6 w-px bg-borde sm:block"
                      aria-hidden="true"
                    />

                    <button
                      type="button"
                      data-testid="btn-asistente"
                      aria-expanded={asistenteAbierto}
                      aria-controls="panel-asistente"
                      onClick={() => {
                        setProyectosAbierto(false);
                        setAsistenteAbierto((abierto) => !abierto);
                      }}
                      className={`inline-flex items-center gap-2 rounded-md border px-3 py-2 text-xs font-medium ${
                        asistenteAbierto
                          ? "border-acento bg-acento/10 text-acento-osc"
                          : "border-slate-200 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      <MessageSquare className="h-4 w-4" />
                      Asistente
                    </button>
                  </div>

                {mensajePdf ? (
                  <p
                    data-testid="mensaje-pdf"
                    role="status"
                    className="mt-3 rounded-md bg-sky-50 px-3 py-2 text-xs text-sky-900"
                  >
                    {mensajePdf}
                  </p>
                ) : null}

                {mensajeBc3 ? (
                  <p
                    data-testid="mensaje-bc3"
                    role="status"
                    className="mt-3 rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-900"
                  >
                    {mensajeBc3}
                  </p>
                ) : null}

                <div className="mt-3 flex flex-wrap items-center gap-3 text-xs text-slate-600">
                  <span
                    data-testid="badge-escala"
                    className={`rounded-full px-3 py-1 font-medium ${
                      escala
                        ? "bg-emerald-50 text-emerald-800"
                        : "bg-slate-100 text-slate-500"
                    }`}
                  >
                    {escala
                      ? formatearEscala(escala, sistema)
                      : "escala sin calibrar"}
                  </span>
                  <span className="rounded-full bg-panel-2 px-2.5 py-1 text-[11px] text-tinta-2 md:hidden">
                    {estadoPlano}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <CalendarDays className="h-3.5 w-3.5" />
                    {items.length} mediciones
                  </span>
                  {paginas > 1 && (
                    <span className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        aria-label="Página anterior"
                        onClick={() => cambiarPagina(pagina - 1)}
                        disabled={pagina <= 1}
                        className="rounded p-1 hover:bg-slate-100 disabled:opacity-40"
                      >
                        <ChevronLeft className="h-4 w-4" />
                      </button>
                      <span>
                        Página {pagina} / {paginas}
                      </span>
                      <button
                        type="button"
                        aria-label="Página siguiente"
                        onClick={() => cambiarPagina(pagina + 1)}
                        disabled={pagina >= paginas}
                        className="rounded p-1 hover:bg-slate-100 disabled:opacity-40"
                      >
                        <ChevronRight className="h-4 w-4" />
                      </button>
                    </span>
                  )}
                </div>
              </div>

              <Lienzo
                key={`lienzo-${proyecto.id}-${archivoPlano ?? "vacio"}-${version}`}
                imagen={imagen}
                ancho={dimensiones.ancho}
                alto={dimensiones.alto}
                items={itemsVisibles}
                seleccion={seleccion}
                herramienta={herramienta}
                onSeleccion={setSeleccion}
                onPunto={alPunto}
                onCerrar={alCerrar}
                onRect={alRect}
                onCalibrar={(px) => setCalibracionPx(px)}
              />

              {sugerencia && (
                <BannerSugerencia
                  sugerencia={sugerencia}
                  onAplicar={aplicarSugerencia}
                  onIgnorar={() => setSugerencia(null)}
                />
              )}

              <section className="space-y-2" aria-labelledby="mesa-mediciones">
                <div className="flex flex-wrap items-end justify-between gap-2">
                  <div>
                    <h2
                      id="mesa-mediciones"
                      className="text-sm font-semibold text-tinta"
                    >
                      Mediciones
                    </h2>
                    <p className="text-xs text-tinta-3">
                      Cantidades calculadas en servidor. Edita la etiqueta y el
                      precio, o borra con opción de deshacer.
                    </p>
                  </div>
                  <span className="rounded-full bg-panel-2 px-2.5 py-1 text-[11px] font-medium text-tinta-2">
                    {items.length} {items.length === 1 ? "medición" : "mediciones"}
                  </span>
                </div>
                <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                  <table
                    data-testid="tabla-mediciones"
                    className="min-w-full divide-y divide-slate-200 text-sm"
                  >
                    <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                      <tr>
                        <th className="px-4 py-2">Tipo</th>
                        <th className="px-4 py-2">Etiqueta</th>
                        <th className="px-4 py-2 text-right">Valor</th>
                        <th className="px-4 py-2">Unidad</th>
                        <th className="px-4 py-2 text-right">Precio</th>
                        <th className="px-4 py-2 text-right">Acciones</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {items.length === 0 && (
                        <tr>
                          <td
                            colSpan={6}
                            className="px-4 py-8 text-center text-xs text-slate-500"
                          >
                            Todavía no hay mediciones en este proyecto. Dibuja en
                            el lienzo o importa partidas desde CAD o BIM.
                          </td>
                        </tr>
                      )}
                      {items.map((item) => (
                        <tr key={item.id}>
                          <td className="px-4 py-2 text-slate-600">
                            {ETIQUETA_TIPO[item.tipo]}
                          </td>
                          <td className="px-4 py-2">
                            <div className="font-medium text-slate-900">
                              {item.etiqueta}
                            </div>
                            <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-[10px] uppercase tracking-wide text-tinta-3">
                              <span>{item.origen}</span>
                              {paginas > 1 ? (
                                <>
                                  <span aria-hidden="true">·</span>
                                  <span>pág. {item.pagina || 1}</span>
                                </>
                              ) : null}
                            </div>
                          </td>
                          <td className="px-4 py-2 text-right tabular-nums text-slate-700">
                            {numeroVisible(item)}
                          </td>
                          <td className="px-4 py-2 text-slate-600">
                            {item._local ? "—" : item.unidad}
                          </td>
                          <td className="px-4 py-2 text-right tabular-nums text-slate-600">
                            {formatearPrecio(item.precio)}
                          </td>
                          <td className="px-4 py-2">
                            <div className="flex justify-end gap-1">
                              <button
                                type="button"
                                aria-label={`Editar ${item.etiqueta}`}
                                title={`Editar ${item.etiqueta}`}
                                onClick={() => setMedicionEditando(item)}
                                className="rounded p-1.5 text-tinta-3 hover:bg-panel-2 hover:text-tinta"
                              >
                                <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                              <button
                                type="button"
                                aria-label={`Borrar ${item.etiqueta}`}
                                title={`Borrar ${item.etiqueta}`}
                                onClick={() => eliminarMedicion(item)}
                                className="rounded p-1.5 text-tinta-3 hover:bg-red-50 hover:text-red-700"
                              >
                                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <div className="space-y-2">
                <div>
                  <h2 className="text-sm font-semibold text-tinta">
                    Automatización y modelos
                  </h2>
                  <p className="text-xs text-tinta-3">
                    Añade partidas desde el plano, revisa capas DXF o genera un
                    modelo 3D. Todo se guarda en la misma medición.
                  </p>
                </div>
                <div className="grid gap-4 xl:grid-cols-2">
                  <PanelAutomedir
                    key={`automedir-${proyecto.id}-${archivoPlano ?? "sin-plano"}`}
                    proyectoId={proyecto.id}
                    tipoPlano={tipoPlano}
                    onAplicar={aplicarAutomedicion}
                  />
                  {geometria && (
                    <PanelCad
                      key={`cad-${proyecto.id}-${archivoPlano ?? "dxf"}`}
                      geometria={geometria}
                      ocultas={ocultas}
                      estado={estadoCad}
                      importadas={refsImportadas}
                      onToggleCapa={alternarCapa}
                      onAplicarUnidades={aplicarUnidades}
                      onImportar={importarDxf}
                    />
                  )}
                  <PanelFreecad
                    key={proyecto.id}
                    proyectoId={proyecto.id}
                    nombre={proyecto.nombre}
                    escala={escala}
                    items={items}
                    estado={estadoCad}
                    onVolumenes={agregarVolumenes}
                  />
                </div>
              </div>
            </>
          )}

            <div className="space-y-2">
              <div>
                <h2 className="text-sm font-semibold text-tinta">
                  BIM y coordinación
                </h2>
                <p className="text-xs text-tinta-3">
                  Inspecciona modelos IFC y coordina incidencias BCF. Estas
                  herramientas funcionan aunque no haya un proyecto abierto.
                </p>
              </div>
              <div className="grid gap-4 xl:grid-cols-2">
                <PanelIfc />
                <PanelBcf
                  proyectoId={proyecto?.id ?? null}
                  proyectoNombre={proyecto?.nombre ?? null}
                  onVolumenes={agregarVolumenes}
                />
              </div>
            </div>
          </div>
        </main>

        {proyecto ? (
          <>
            {asistenteAbierto ? (
              <div
                aria-hidden="true"
                onClick={() => setAsistenteAbierto(false)}
                className="fixed inset-0 z-30 bg-slate-950/40 lg:hidden"
              />
            ) : null}
            <PanelAsistente
              key={proyecto.id}
              abierto={asistenteAbierto}
              proyectoId={proyecto.id}
              contexto={contextoAsistente}
              guardar={guardar}
              onCerrar={() => setAsistenteAbierto(false)}
            />
          </>
        ) : null}
      </div>

      {modalProyecto && (
        <ModalProyecto
          creando={creando}
          onCerrar={() => setModalProyecto(false)}
          onCrear={crear}
        />
      )}

      {proyectoABorrar && (
        <Modal
          titulo="Borrar proyecto"
          descripcion={`Se eliminarán «${proyectoABorrar.nombre}» y todas sus mediciones. Esta acción no se puede deshacer.`}
          onClose={() => {
            if (!borrando) {
              setProyectoABorrar(null);
            }
          }}
          tamano="sm"
        >
          <div className="space-y-4">
            <p className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900">
              Antes de borrar, comprueba que no necesitas el dossier ni el BC3
              del proyecto.
            </p>
            {errorBorrado && (
              <p
                role="alert"
                className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-900"
              >
                {errorBorrado}
              </p>
            )}
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setProyectoABorrar(null)}
                disabled={borrando}
                className="rounded-md border border-borde bg-panel-2 px-3 py-2 text-xs font-medium text-tinta-2 hover:border-acento/60 disabled:opacity-50"
              >
                Cancelar
              </button>
              <button
                type="button"
                onClick={() => void confirmarBorrado()}
                disabled={borrando}
                className="rounded-md bg-red-600 px-3 py-2 text-xs font-medium text-white hover:bg-red-700 disabled:opacity-60"
              >
                {borrando ? "Borrando…" : "Borrar proyecto"}
              </button>
            </div>
          </div>
        </Modal>
      )}

      {medicionEditando && (
        <ModalMedicion
          item={medicionEditando}
          onCerrar={() => setMedicionEditando(null)}
          onGuardar={guardarMedicion}
        />
      )}

      {calibracionPx !== null && (
        <ModalCalibracion
          px={calibracionPx}
          onCancelar={() => setCalibracionPx(null)}
          onAplicar={aplicarCalibracion}
        />
      )}
    </div>
  );
}
