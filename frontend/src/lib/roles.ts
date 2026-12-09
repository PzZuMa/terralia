import {
  ROL_PLATAFORMA,
  ROLES_ESTUDIO,
  type Rol,
  type RolUsuario,
  type User,
} from "@/types";

export const ROLES_EQUIPO = ROLES_ESTUDIO.filter(
  (rol): rol is Exclude<RolUsuario, "gestor"> => rol !== "gestor",
);

export interface OpcionRol {
  valor: RolUsuario;
  etiqueta: string;
  descripcion: string;
}

/**
 * Orden canónico de roles, de menos a más permisos. Todos los selectores de
 * alta y gestión (plataforma y oficina) deben pintar este orden:
 * delineante < operador = técnico < socio < estudio < gestor.
 *
 * Operador y Técnico tienen hoy los mismos permisos efectivos; se mantienen
 * ambos porque la diferencia es organizativa, no funcional.
 */
export const ROLES_USUARIO: OpcionRol[] = [
  {
    valor: "delineante",
    etiqueta: "Delineante",
    descripcion:
      "Oficina operativa; sin economía, certificaciones ni datos del estudio.",
  },
  {
    valor: "operator",
    etiqueta: "Operador",
    descripcion:
      "Oficina operativa y certificaciones; sin economía ni datos del estudio.",
  },
  {
    valor: "tecnico",
    etiqueta: "Técnico",
    descripcion:
      "Mismos permisos que Operador; la diferencia entre ambos es organizativa.",
  },
  {
    valor: "socio",
    etiqueta: "Socio",
    descripcion:
      "Añade economía, jefatura de horas, exportación y acta; sin datos del estudio ni usuarios.",
  },
  {
    valor: "estudio",
    etiqueta: "Estudio",
    descripcion:
      "Añade los datos del estudio (Estudio, Datos y Vigilancia); sin gestión de usuarios.",
  },
  {
    valor: "gestor",
    etiqueta: "Gestor",
    descripcion:
      "Acceso completo, incluida la gestión de usuarios del estudio.",
  },
];

/**
 * Matriz de vistas de la oficina. Replica los permisos del backend:
 * - Economía (plan, honorarios y apuntes) solo socio, estudio o gestor.
 * - Datos del estudio y vigilancia solo estudio o gestor; las trazas de
 *   auditoría se consultan desde plataforma.
 * - Certificaciones veta al delineante (divergencia heredada del legacy).
 * - La gestión de usuarios queda reservada al gestor del estudio.
 */
export const ROLES_ECONOMIA: Rol[] = ["socio", "estudio", "gestor"];
export const ROLES_ESTUDIO_TITULAR: Rol[] = ["estudio", "gestor"];
export const ROLES_SIN_DELINEANTE: Rol[] = ROLES_ESTUDIO.filter(
  (rol) => rol !== "delineante",
);
export const ROLES_GESTION_USUARIOS: Rol[] = ["gestor"];

export const RUTA_INICIO_OFICINA = "/oficina";

export function esAdminPlataforma(user: User | null | undefined): boolean {
  return user?.role === ROL_PLATAFORMA && user.asiento_id === null;
}

export function esGestor(user: User | null | undefined): boolean {
  return user?.role === "gestor" && Boolean(user.asiento_id);
}

export function esUsuarioEstudio(user: User | null | undefined): boolean {
  return Boolean(user?.asiento_id) && user?.role !== ROL_PLATAFORMA;
}

export function destinoInicial(user: User | null | undefined): string {
  return esAdminPlataforma(user) ? "/plataforma" : RUTA_INICIO_OFICINA;
}

export function etiquetaRol(rol: Rol | string): string {
  if (rol === ROL_PLATAFORMA) {
    return "Admin de plataforma";
  }
  return ROLES_USUARIO.find((opcion) => opcion.valor === rol)?.etiqueta ?? rol;
}

/** Resumen de lo que puede ver cada rol, para las pantallas de alta y gestión. */
export function descripcionRol(rol: Rol | string): string {
  if (rol === ROL_PLATAFORMA) {
    return "Administración de plataforma, fuera de la oficina de cualquier estudio.";
  }
  return (
    ROLES_USUARIO.find((opcion) => opcion.valor === rol)?.descripcion ?? ""
  );
}
