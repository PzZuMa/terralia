import type { RolUsuario } from "@/types";

/** Roles que puede gestionar el gestor de su propio estudio. */
export type RolEquipo = Exclude<RolUsuario, "gestor">;

export interface UsuarioEstudio {
  id: string;
  email: string;
  codigo: string | null;
  full_name: string;
  role: RolUsuario;
  is_active: boolean;
  asiento_id: string;
  last_login: string | null;
  created_at: string;
  updated_at: string;
  es_gestionable: boolean;
}

export interface NuevoUsuarioEstudio {
  email: string;
  full_name: string;
  password: string;
  role: RolEquipo;
}

export interface CambiosUsuarioEstudio {
  full_name?: string;
  role?: RolEquipo;
  is_active?: boolean;
}
