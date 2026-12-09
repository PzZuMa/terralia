import clsx from "clsx";
import { ChevronRight, LogOut, Menu, Search, X } from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";

import { PaletaBusqueda } from "@/components/PaletaBusqueda";
import { useAuth } from "@/hooks/useAuth";
import type { Rol } from "@/types";

export interface EnlaceShell {
  to: string;
  etiqueta: string;
  icono: ReactNode;
  end?: boolean;
  /** Si se indica, el enlace solo se muestra a esos roles. */
  soloRoles?: Rol[];
}

export interface GrupoShell {
  titulo: string;
  enlaces: EnlaceShell[];
}

interface ShellLayoutProps {
  nombre: string;
  subtitulo: string;
  grupos: GrupoShell[];
  children: ReactNode;
  inicio?: EnlaceShell;
  destacado?: EnlaceShell;
  /** Habilita la búsqueda de registros del asiento en la paleta. */
  registros?: boolean;
  /** Ruta del perfil propio; si falta, el nombre del usuario no es enlace. */
  perfilTo?: string;
}

const ATAJO =
  typeof navigator !== "undefined" &&
  /Mac|iPhone|iPad|iPod/i.test(navigator.userAgent)
    ? "⌘K"
    : "Ctrl K";

/** La ruta actual pertenece al enlace, también en sus subrutas. */
function rutaCoincide(pathname: string, to: string): boolean {
  return pathname === to || pathname.startsWith(`${to}/`);
}

function Enlace({
  enlace,
  onNavigate,
}: {
  enlace: EnlaceShell;
  onNavigate?: () => void;
}) {
  return (
    <NavLink
      to={enlace.to}
      end={enlace.end}
      onClick={onNavigate}
      className={({ isActive }) =>
        clsx("nav-lateral", isActive && "nav-lateral-activo")
      }
    >
      <span className="flex items-center gap-2">
        <span aria-hidden="true" className="flex h-4 w-4 items-center justify-center">
          {enlace.icono}
        </span>
        {enlace.etiqueta}
      </span>
    </NavLink>
  );
}

function Navegacion({
  inicio,
  grupos,
  destacado,
  onNavigate,
  rol,
}: {
  inicio?: EnlaceShell;
  grupos: GrupoShell[];
  destacado?: EnlaceShell;
  onNavigate?: () => void;
  rol?: Rol;
}) {
  const { pathname } = useLocation();

  const grupoActivo = useMemo(
    () =>
      grupos.find((grupo) =>
        grupo.enlaces.some(
          (enlace) =>
            (!enlace.soloRoles ||
              (rol !== undefined && enlace.soloRoles.includes(rol))) &&
            rutaCoincide(pathname, enlace.to),
        ),
      )?.titulo,
    [grupos, pathname, rol],
  );

  const [overrides, setOverrides] = useState<Record<string, boolean>>({});

  const alternarGrupo = (titulo: string, abierto: boolean) => {
    setOverrides((previos) =>
      previos[titulo] === abierto
        ? previos
        : { ...previos, [titulo]: abierto },
    );
  };

  return (
    <nav className="flex flex-col gap-0.5" aria-label="Navegación principal">
      {inicio ? <Enlace enlace={inicio} onNavigate={onNavigate} /> : null}
      {destacado ? (
        <Enlace enlace={destacado} onNavigate={onNavigate} />
      ) : null}
      {grupos.map((grupo) => {
        const enlaces = grupo.enlaces.filter(
          (enlace) =>
            !enlace.soloRoles || (rol !== undefined && enlace.soloRoles.includes(rol)),
        );
        if (enlaces.length === 0) {
          return null;
        }
        const abierto =
          overrides[grupo.titulo] ?? grupo.titulo === grupoActivo;
        return (
          <details
            key={grupo.titulo}
            className={clsx(
              "grupo-menu",
              grupo.titulo === grupoActivo && "grupo-menu-activo",
            )}
            open={abierto}
          >
            <summary
              onClick={(evento) => {
                evento.preventDefault();
                alternarGrupo(grupo.titulo, !abierto);
              }}
            >
              <ChevronRight
                className="h-3.5 w-3.5 shrink-0"
                aria-hidden="true"
              />
              <span>{grupo.titulo}</span>
            </summary>
            <div className="mt-0.5 flex flex-col gap-px pb-1">
              {enlaces.map((enlace) => (
                <Enlace
                  key={enlace.to}
                  enlace={enlace}
                  onNavigate={onNavigate}
                />
              ))}
            </div>
          </details>
        );
      })}
    </nav>
  );
}

export function ShellLayout({
  nombre,
  subtitulo,
  grupos,
  children,
  inicio,
  destacado,
  registros = true,
  perfilTo,
}: ShellLayoutProps) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [menuAbierto, setMenuAbierto] = useState(false);
  const [paletaAbierta, setPaletaAbierta] = useState(false);

  const abrirPaleta = useCallback(() => setPaletaAbierta(true), []);
  const cerrarPaleta = useCallback(() => setPaletaAbierta(false), []);

  useEffect(() => {
    const alPulsar = (evento: KeyboardEvent) => {
      if (
        evento.repeat ||
        evento.defaultPrevented ||
        evento.isComposing ||
        evento.altKey ||
        !(evento.ctrlKey || evento.metaKey) ||
        evento.key.toLowerCase() !== "k"
      ) {
        return;
      }
      evento.preventDefault();
      setPaletaAbierta((abierta) => !abierta);
    };
    window.addEventListener("keydown", alPulsar);
    return () => window.removeEventListener("keydown", alPulsar);
  }, []);

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const cerrarMenu = () => setMenuAbierto(false);

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-fondo">
      <header className="flex h-[52px] flex-none items-center gap-3 border-b border-borde bg-panel px-3">
        <button
          type="button"
          onClick={() => setMenuAbierto(true)}
          aria-label="Abrir menú"
          className="rounded-md p-1.5 text-tinta-2 hover:bg-panel-2 lg:hidden"
        >
          <Menu className="h-5 w-5" />
        </button>

        <div className="flex items-center gap-2">
          <img src="/logo.svg" alt="" className="h-6 w-6" />
          <div className="leading-tight">
            <p className="text-sm font-bold text-tinta">{nombre}</p>
            <p className="text-[11px] text-tinta-3">{subtitulo}</p>
          </div>
        </div>

        <div className="hidden h-6 w-px bg-borde sm:block" />
        <button
          type="button"
          onClick={abrirPaleta}
          aria-label="Abrir buscador"
          className="hidden w-56 items-center gap-2 rounded-lg border border-borde bg-panel-2/60 py-1.5 pl-3 pr-2 text-left text-sm text-tinta-3 transition hover:border-acento/60 hover:bg-panel-2 sm:flex lg:w-72"
        >
          <Search className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="flex-1 truncate">Buscar…</span>
          <kbd className="shrink-0 rounded border border-borde bg-panel px-1.5 py-0.5 font-sans text-[10px] font-semibold tracking-tight text-tinta-3">
            {ATAJO}
          </kbd>
        </button>
        <button
          type="button"
          onClick={abrirPaleta}
          aria-label="Abrir buscador"
          className="rounded-md p-1.5 text-tinta-2 hover:bg-panel-2 sm:hidden"
        >
          <Search className="h-5 w-5" aria-hidden="true" />
        </button>

        <div className="flex-1" />

        <div className="hidden text-right leading-tight sm:block">
          {perfilTo ? (
            <Link
              to={perfilTo}
              aria-label="Abrir perfil"
              className="block rounded-md px-1 py-0.5 hover:bg-panel-2"
            >
              <p className="text-[12.5px] font-medium text-tinta">
                {user?.full_name || user?.email}
              </p>
              <p className="text-[11px] text-tinta-3">{user?.email}</p>
            </Link>
          ) : (
            <>
              <p className="text-[12.5px] font-medium text-tinta">
                {user?.full_name || user?.email}
              </p>
              <p className="text-[11px] text-tinta-3">{user?.email}</p>
            </>
          )}
        </div>

        <button type="button" onClick={handleLogout} className="btn btn-mini">
          <LogOut className="h-4 w-4" aria-hidden="true" />
          Salir
        </button>
      </header>

      <div className="flex min-h-0 flex-1">
        <aside className="relative hidden w-[220px] flex-none border-r border-borde bg-panel lg:block">
          <div className="sidebar-scroll h-full overflow-y-auto px-4 py-2 pb-12">
            <Navegacion
              inicio={inicio}
              grupos={grupos}
              destacado={destacado}
              rol={user?.role}
            />
          </div>
          <div
            aria-hidden="true"
            className="sidebar-fade pointer-events-none absolute inset-x-0 bottom-0 h-12"
          />
        </aside>

        <main className="min-w-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6 lg:px-7 lg:py-6">
          {children}
        </main>
      </div>

      {menuAbierto ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div
            className="absolute inset-0 bg-slate-950/50"
            onClick={cerrarMenu}
          />
          <aside className="absolute inset-y-0 left-0 w-[270px] bg-panel shadow-xl">
            <div className="sidebar-scroll h-full overflow-y-auto px-4 py-2 pb-12">
              <div className="mb-2 flex items-center justify-between px-1">
                <div className="flex items-center gap-2">
                  <img src="/logo.svg" alt="" className="h-5 w-5" />
                  <span className="text-sm font-bold text-tinta">{nombre}</span>
                </div>
                <button
                  type="button"
                  onClick={cerrarMenu}
                  aria-label="Cerrar menú"
                  className="rounded-md p-1 text-tinta-2 hover:bg-panel-2"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              <Navegacion
                inicio={inicio}
                grupos={grupos}
                destacado={destacado}
                onNavigate={cerrarMenu}
                rol={user?.role}
              />
            </div>
            <div
              aria-hidden="true"
              className="sidebar-fade pointer-events-none absolute inset-x-0 bottom-0 h-12"
            />
          </aside>
        </div>
      ) : null}

      {paletaAbierta ? (
        <PaletaBusqueda
          grupos={grupos}
          inicio={inicio}
          destacado={destacado}
          rol={user?.role}
          registros={registros}
          onCerrar={cerrarPaleta}
        />
      ) : null}
    </div>
  );
}
