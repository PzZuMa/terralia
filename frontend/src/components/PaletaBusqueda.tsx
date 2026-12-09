import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as EventoTeclado,
  type ReactNode,
} from "react";

import { useQuery } from "@tanstack/react-query";
import {
  CornerDownLeft,
  FileSearch,
  LoaderCircle,
  Search,
} from "lucide-react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";

import { buscarGlobal } from "@/api/busqueda";
import { mensajeError } from "@/api/errores";
import type { EnlaceShell, GrupoShell } from "@/components/ShellLayout";
import type { Rol } from "@/types";
import type { ResultadoBusqueda } from "@/types/oficina";

/** Plegado sin acentos: «economia» encuentra «Economía». */
function plegar(texto: string): string {
  return texto
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

/** Términos extra que no aparecen en la etiqueta del menú. */
const SINONIMOS: Record<string, string> = {
  clientes: "contactos cartera fichas",
  encargos: "ofertas propuestas leads comercial",
  peritaciones: "peritos peritajes informes",
  expedientes: "obras proyectos",
  ordenes: "orden trabajo df",
  certificaciones: "certificados cobros facturas",
  actas: "visitas obra",
  licencias: "permisos licencia ayuntamiento",
  tareas: "pendientes todo checklist",
  "acta-evaluacion": "evaluacion consultas",
  economia: "honorarios costes rentabilidad presupuesto",
  apuntes: "gastos",
  horas: "tiempo imputacion imputar",
  diario: "bitacora visitas incidencias fotos",
  organizacion: "equipo agentes ia organigrama",
  copiloto: "ia asistente inteligencia",
  normativa: "leyes legislacion boe",
  asistente: "chat ia",
  lecciones: "formacion aprender",
  estudio: "empresa despacho",
  "datos-estudio": "diagnostico formulario",
  vigilancia: "boe alertas",
  usuarios: "equipo personas roles",
  perfil: "cuenta contrasena password preferencias",
  mesa: "planos mediciones presupuesto cad dibujo",
  plataforma: "panel inicio backoffice",
  estudios: "asientos estudios",
  admins: "administradores plataforma",
  asistencia: "soporte ayuda usuarios",
  auditoria: "trazas ledger eventos",
};

function claveRuta(destino: string): string {
  const ruta = destino.split("?")[0];
  const partes = ruta.split("/").filter(Boolean);
  return partes[partes.length - 1] ?? ruta;
}

interface Seccion {
  clave: string;
  etiqueta: string;
  detalle: string;
  to: string;
  icono: ReactNode;
  texto: string;
}

interface Opcion {
  tipo: "seccion" | "registro";
  clave: string;
  etiqueta: string;
  detalle: string;
  to: string;
  icono: ReactNode;
  vista?: string;
}

interface PaletaBusquedaProps {
  grupos: GrupoShell[];
  inicio?: EnlaceShell;
  destacado?: EnlaceShell;
  rol?: Rol;
  /** Activa la búsqueda de registros del asiento en `/api/buscar`. */
  registros: boolean;
  onCerrar: () => void;
}

function FilaOpcion({
  opcion,
  posicion,
  activa,
  id,
  onElegir,
  onSenalar,
}: {
  opcion: Opcion;
  posicion: number;
  activa: boolean;
  id: string;
  onElegir: (opcion: Opcion) => void;
  onSenalar: (posicion: number) => void;
}) {
  return (
    <button
      type="button"
      role="option"
      id={id}
      aria-selected={activa}
      onClick={() => onElegir(opcion)}
      onMouseEnter={() => onSenalar(posicion)}
      className={
        activa
          ? "flex w-full items-center gap-3 rounded-lg bg-acento/10 px-3 py-2 text-left"
          : "flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left hover:bg-panel-2"
      }
    >
      <span
        aria-hidden="true"
        className={
          activa
            ? "flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-acento/30 bg-acento/15 text-acento-osc"
            : "flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-borde/70 bg-panel-2 text-tinta-2"
        }
      >
        {opcion.icono}
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2">
          <span className="truncate text-[13.5px] font-medium text-tinta">
            {opcion.etiqueta}
          </span>
          {opcion.vista ? (
            <span className="shrink-0 rounded bg-panel-2 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-tinta-3">
              {opcion.vista}
            </span>
          ) : null}
        </span>
        {opcion.detalle ? (
          <span className="mt-0.5 block truncate text-[11.5px] text-tinta-3">
            {opcion.detalle}
          </span>
        ) : null}
      </span>
      <CornerDownLeft
        aria-hidden="true"
        className={
          activa
            ? "h-4 w-4 shrink-0 text-acento"
            : "h-4 w-4 shrink-0 text-transparent"
        }
      />
    </button>
  );
}

/**
 * Paleta de búsqueda global al estilo Spotlight (EX-30).
 *
 * Se abre con Ctrl/⌘+K. Sin texto lista las secciones del menú permitidas por
 * el rol; con dos o más caracteres añade los registros de `/api/buscar`. Se
 * recorre con flechas y se abre con Enter.
 */
export function PaletaBusqueda({
  grupos,
  inicio,
  destacado,
  rol,
  registros,
  onCerrar,
}: PaletaBusquedaProps) {
  const navigate = useNavigate();
  const identificador = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const entrada = useRef<HTMLInputElement>(null);
  const [texto, setTexto] = useState("");
  const [consulta, setConsulta] = useState("");
  const [indice, setIndice] = useState(0);

  useEffect(() => {
    const temporizador = window.setTimeout(() => {
      setConsulta(texto.trim());
    }, 220);
    return () => window.clearTimeout(temporizador);
  }, [texto]);

  const consultaTexto = texto.trim();
  const pendiente =
    registros && consultaTexto.length >= 2 && consultaTexto !== consulta;
  const activa = registros && consulta.length >= 2;
  const busqueda = useQuery({
    queryKey: ["buscar", consulta],
    queryFn: () => buscarGlobal(consulta),
    enabled: activa,
    staleTime: 30_000,
  });

  const secciones = useMemo(() => {
    const lista: Seccion[] = [];
    const agregar = (enlace: EnlaceShell, categoria: string) => {
      if (
        enlace.soloRoles &&
        (rol === undefined || !enlace.soloRoles.includes(rol))
      ) {
        return;
      }
      const clave = claveRuta(enlace.to);
      lista.push({
        clave: `seccion:${enlace.to}`,
        etiqueta: enlace.etiqueta,
        detalle: categoria,
        to: enlace.to,
        icono: enlace.icono,
        texto: plegar(
          `${enlace.etiqueta} ${categoria} ${clave} ${SINONIMOS[clave] ?? ""}`,
        ),
      });
    };
    if (inicio) {
      agregar(inicio, "Inicio");
    }
    if (destacado) {
      agregar(destacado, "Espacio de trabajo");
    }
    grupos.forEach((grupo) => {
      grupo.enlaces.forEach((enlace) => agregar(enlace, grupo.titulo));
    });
    return lista;
  }, [grupos, inicio, destacado, rol]);

  const iconosPorColeccion = useMemo(() => {
    const mapa = new Map<string, ReactNode>();
    secciones.forEach((seccion) => {
      const coincidencia = seccion.to.match(/^\/oficina\/([^/?]+)$/);
      if (coincidencia && !mapa.has(coincidencia[1])) {
        mapa.set(coincidencia[1], seccion.icono);
      }
    });
    return mapa;
  }, [secciones]);

  const terminos = useMemo(
    () => plegar(consultaTexto).split(/\s+/).filter(Boolean),
    [consultaTexto],
  );

  const seccionesFiltradas = useMemo(() => {
    if (terminos.length === 0) {
      return secciones;
    }
    return secciones.filter((seccion) =>
      terminos.every((termino) => seccion.texto.includes(termino)),
    );
  }, [secciones, terminos]);

  const resultados = useMemo<ResultadoBusqueda[]>(
    () => (activa && !pendiente ? (busqueda.data ?? []) : []),
    [activa, pendiente, busqueda.data],
  );

  const opciones = useMemo<Opcion[]>(() => {
    const deSeccion: Opcion[] = seccionesFiltradas.map((seccion) => ({
      tipo: "seccion",
      clave: seccion.clave,
      etiqueta: seccion.etiqueta,
      detalle: seccion.detalle,
      to: seccion.to,
      icono: seccion.icono,
    }));
    const deRegistro: Opcion[] = resultados.map((resultado) => ({
      tipo: "registro",
      clave: `registro:${resultado.col}:${resultado.id}`,
      etiqueta: resultado.titulo,
      detalle: resultado.detalle,
      to: `/oficina/${resultado.col}?destacar=${resultado.id}`,
      icono:
        iconosPorColeccion.get(resultado.col) ?? (
          <FileSearch className="h-4 w-4" />
        ),
      vista: resultado.vista,
    }));
    return [...deSeccion, ...deRegistro];
  }, [seccionesFiltradas, resultados, iconosPorColeccion]);

  const indiceActivo =
    opciones.length === 0 ? -1 : indice % opciones.length;
  const idOpcion = (posicion: number) =>
    `${identificador}-opcion-${posicion}`;

  useEffect(() => {
    const overflowPrevio = document.body.style.overflow;
    const focoPrevio = document.activeElement as HTMLElement | null;
    document.body.style.overflow = "hidden";
    const fotograma = window.requestAnimationFrame(() =>
      entrada.current?.focus(),
    );

    return () => {
      window.cancelAnimationFrame(fotograma);
      document.body.style.overflow = overflowPrevio;
      focoPrevio?.focus?.();
    };
  }, []);

  useEffect(() => {
    const alPulsar = (evento: KeyboardEvent) => {
      if (evento.key === "Escape") {
        evento.preventDefault();
        evento.stopPropagation();
        onCerrar();
      } else if (evento.key === "Tab") {
        evento.preventDefault();
        entrada.current?.focus();
      }
    };
    document.addEventListener("keydown", alPulsar, true);
    return () => document.removeEventListener("keydown", alPulsar, true);
  }, [onCerrar]);

  useEffect(() => {
    document
      .getElementById(`${identificador}-opcion-${indiceActivo}`)
      ?.scrollIntoView({ block: "nearest" });
  }, [identificador, indiceActivo]);

  const abrir = (opcion: Opcion | undefined) => {
    if (!opcion) {
      return;
    }
    onCerrar();
    navigate(opcion.to);
  };

  const alTeclear = (evento: EventoTeclado<HTMLInputElement>) => {
    if (evento.nativeEvent.isComposing) {
      return;
    }
    if (evento.key === "ArrowDown") {
      evento.preventDefault();
      if (opciones.length > 0) {
        setIndice((previo) => (previo + 1) % opciones.length);
      }
    } else if (evento.key === "ArrowUp") {
      evento.preventDefault();
      if (opciones.length > 0) {
        setIndice((previo) => (previo - 1 + opciones.length) % opciones.length);
      }
    } else if (evento.key === "Home") {
      evento.preventDefault();
      setIndice(0);
    } else if (evento.key === "End") {
      evento.preventDefault();
      setIndice(Math.max(0, opciones.length - 1));
    } else if (evento.key === "Enter") {
      evento.preventDefault();
      abrir(opciones[indiceActivo]);
    }
  };

  const sinResultados =
    consultaTexto.length > 0 &&
    seccionesFiltradas.length === 0 &&
    resultados.length === 0 &&
    !pendiente &&
    !busqueda.isFetching &&
    !busqueda.isError &&
    !(registros && consultaTexto.length === 1);

  const pie = registros
    ? "Registros del estudio y todas las secciones"
    : "Todas las secciones de la plataforma";

  return createPortal(
    <div
      className="paleta-velo fixed inset-0 z-[70] flex items-start justify-center overflow-y-auto bg-slate-950/30 p-4 pt-[10vh] backdrop-blur-md sm:pt-[14vh]"
      onMouseDown={(evento) => {
        if (evento.target === evento.currentTarget) {
          onCerrar();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Buscar y navegar"
        className="paleta-entrada w-full max-w-[640px] overflow-hidden rounded-2xl border border-white/70 bg-panel/95 shadow-[0_28px_80px_-20px_rgba(15,23,42,0.55)] ring-1 ring-slate-950/5 backdrop-blur-2xl"
      >
        <div className="flex items-center gap-3 border-b border-borde/70 px-4">
          <Search
            aria-hidden="true"
            className="h-5 w-5 shrink-0 text-tinta-3"
          />
          <input
            ref={entrada}
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls={`${identificador}-lista`}
            aria-autocomplete="list"
            aria-activedescendant={
              indiceActivo >= 0 ? idOpcion(indiceActivo) : undefined
            }
            aria-label={
              registros ? "Buscar en oficina" : "Buscar en plataforma"
            }
            placeholder={
              registros
                ? "Buscar secciones o registros…"
                : "Buscar una sección…"
            }
            autoComplete="off"
            spellCheck={false}
            value={texto}
            onChange={(evento) => {
              setTexto(evento.target.value);
              setIndice(0);
            }}
            onKeyDown={alTeclear}
            className="h-[58px] min-w-0 flex-1 bg-transparent text-[17px] text-tinta outline-none placeholder:text-tinta-3"
          />
          <kbd className="hidden shrink-0 rounded-md border border-borde bg-panel-2 px-1.5 py-0.5 font-sans text-[10px] font-semibold text-tinta-3 sm:block">
            esc
          </kbd>
        </div>

        <div
          id={`${identificador}-lista`}
          role="listbox"
          aria-label="Resultados de búsqueda"
          className="max-h-[min(58vh,460px)] overflow-y-auto overscroll-contain px-2 py-2"
        >
          {seccionesFiltradas.length > 0 ? (
            <div
              role="group"
              aria-labelledby={`${identificador}-secciones`}
            >
              <p
                id={`${identificador}-secciones`}
                className="px-3 pb-1 pt-2 text-[10px] font-bold uppercase tracking-[0.12em] text-tinta-3"
              >
                Secciones
              </p>
              {opciones
                .slice(0, seccionesFiltradas.length)
                .map((opcion, posicion) => (
                  <FilaOpcion
                    key={opcion.clave}
                    id={idOpcion(posicion)}
                    opcion={opcion}
                    posicion={posicion}
                    activa={posicion === indiceActivo}
                    onElegir={abrir}
                    onSenalar={setIndice}
                  />
                ))}
            </div>
          ) : null}

          {registros &&
          consultaTexto.length >= 2 &&
          (pendiente || busqueda.isFetching) ? (
            <p
              role="status"
              className="flex items-center gap-2 px-3 py-3 text-sm text-tinta-3"
            >
              <LoaderCircle
                aria-hidden="true"
                className="h-4 w-4 animate-spin"
              />
              Buscando registros…
            </p>
          ) : null}

          {activa && !pendiente && busqueda.isError ? (
            <p className="px-3 py-3 text-sm text-red-700">
              {mensajeError(busqueda.error)}
            </p>
          ) : null}

          {activa &&
          !pendiente &&
          !busqueda.isFetching &&
          !busqueda.isError &&
          resultados.length > 0 ? (
            <div
              role="group"
              aria-labelledby={`${identificador}-registros`}
            >
              <p
                id={`${identificador}-registros`}
                className="px-3 pb-1 pt-2 text-[10px] font-bold uppercase tracking-[0.12em] text-tinta-3"
              >
                Registros
              </p>
              {opciones
                .slice(seccionesFiltradas.length)
                .map((opcion, posicion) => {
                  const indiceOpcion =
                    seccionesFiltradas.length + posicion;
                  return (
                    <FilaOpcion
                      key={opcion.clave}
                      id={idOpcion(indiceOpcion)}
                      opcion={opcion}
                      posicion={indiceOpcion}
                      activa={indiceOpcion === indiceActivo}
                      onElegir={abrir}
                      onSenalar={setIndice}
                    />
                  );
                })}
            </div>
          ) : null}

          {registros && consultaTexto.length === 1 ? (
            <p className="px-3 py-3 text-sm text-tinta-3">
              Escribe al menos 2 caracteres para buscar registros.
            </p>
          ) : null}

          {sinResultados ? (
            <p className="px-3 py-6 text-center text-sm text-tinta-3">
              Sin resultados para «{consultaTexto}».
            </p>
          ) : null}

          {consultaTexto.length === 0 && seccionesFiltradas.length === 0 ? (
            <p className="px-3 py-6 text-center text-sm text-tinta-3">
              No hay secciones disponibles para tu rol.
            </p>
          ) : null}
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-borde/70 bg-panel-2/60 px-4 py-2 text-[11px] text-tinta-3">
          <span className="flex items-center gap-3">
            <span className="flex items-center gap-1">
              <kbd className="rounded border border-borde bg-panel px-1 font-sans text-[10px]">
                ↑
              </kbd>
              <kbd className="rounded border border-borde bg-panel px-1 font-sans text-[10px]">
                ↓
              </kbd>
              mover
            </span>
            <span className="flex items-center gap-1">
              <kbd className="rounded border border-borde bg-panel px-1 font-sans text-[10px]">
                ↵
              </kbd>
              abrir
            </span>
            <span className="hidden items-center gap-1 sm:flex">
              <kbd className="rounded border border-borde bg-panel px-1 font-sans text-[10px]">
                esc
              </kbd>
              cerrar
            </span>
          </span>
          <span className="hidden truncate sm:block">{pie}</span>
        </div>
      </div>
    </div>,
    document.body,
  );
}
