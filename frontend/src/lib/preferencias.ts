import { useCallback, useEffect, useState } from "react";

export type Densidad = "comoda" | "compacta";
export type VistaTareas = "tablero" | "lista";

export interface Preferencias {
  /** Densidad de las tablas de oficina. */
  densidad: Densidad;
  /** Confirmar antes de borrar (por defecto, sí). */
  confirmarBorrado: boolean;
  /** Vista inicial al abrir Tareas. */
  vistaTareas: VistaTareas;
}

export const PREFERENCIAS_POR_DEFECTO: Preferencias = {
  densidad: "comoda",
  confirmarBorrado: true,
  vistaTareas: "tablero",
};

const CLAVE = "terralia_preferencias";
const EVENTO = "terralia:preferencias";

function esDensidad(valor: unknown): valor is Densidad {
  return valor === "comoda" || valor === "compacta";
}

function esVistaTareas(valor: unknown): valor is VistaTareas {
  return valor === "tablero" || valor === "lista";
}

export function leerPreferencias(): Preferencias {
  if (typeof window === "undefined") {
    return PREFERENCIAS_POR_DEFECTO;
  }
  try {
    const crudo = window.localStorage.getItem(CLAVE);
    if (!crudo) {
      return PREFERENCIAS_POR_DEFECTO;
    }
    const datos = JSON.parse(crudo) as Partial<Preferencias> | null;
    return {
      densidad: esDensidad(datos?.densidad)
        ? datos.densidad
        : PREFERENCIAS_POR_DEFECTO.densidad,
      confirmarBorrado:
        typeof datos?.confirmarBorrado === "boolean"
          ? datos.confirmarBorrado
          : PREFERENCIAS_POR_DEFECTO.confirmarBorrado,
      vistaTareas: esVistaTareas(datos?.vistaTareas)
        ? datos.vistaTareas
        : PREFERENCIAS_POR_DEFECTO.vistaTareas,
    };
  } catch {
    return PREFERENCIAS_POR_DEFECTO;
  }
}

export function aplicarPreferencias(preferencias: Preferencias): void {
  if (typeof document === "undefined") {
    return;
  }
  document.documentElement.dataset.densidad = preferencias.densidad;
}

export function guardarPreferencias(preferencias: Preferencias): void {
  if (typeof window === "undefined") {
    return;
  }
  window.localStorage.setItem(CLAVE, JSON.stringify(preferencias));
  aplicarPreferencias(preferencias);
  window.dispatchEvent(new CustomEvent(EVENTO));
}

/** Aplica la densidad al arrancar, aunque el usuario no abra el perfil. */
aplicarPreferencias(leerPreferencias());

export function usePreferencias() {
  const [preferencias, setPreferencias] = useState<Preferencias>(
    leerPreferencias,
  );

  useEffect(() => {
    const sincronizar = () => setPreferencias(leerPreferencias());
    window.addEventListener(EVENTO, sincronizar);
    window.addEventListener("storage", sincronizar);
    return () => {
      window.removeEventListener(EVENTO, sincronizar);
      window.removeEventListener("storage", sincronizar);
    };
  }, []);

  const actualizar = useCallback((cambios: Partial<Preferencias>) => {
    const siguiente = { ...leerPreferencias(), ...cambios };
    guardarPreferencias(siguiente);
    setPreferencias(siguiente);
  }, []);

  return { preferencias, actualizar };
}
