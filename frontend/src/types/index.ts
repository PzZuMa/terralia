export const ROLES_ESTUDIO = [
  "socio",
  "estudio",
  "gestor",
  "tecnico",
  "delineante",
  "operator",
] as const;

export type RolUsuario = (typeof ROLES_ESTUDIO)[number];

export const ROL_PLATAFORMA = "platform_admin";
export type Rol = RolUsuario | typeof ROL_PLATAFORMA;

export interface User {
  id: string;
  email: string;
  codigo: string | null;
  full_name: string;
  role: Rol;
  is_active: boolean;
  asiento_id: string | null;
  last_login: string | null;
  created_at: string;
}

export interface AuthTokens {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface Asiento {
  id: string;
  codigo: string;
  nombre: string;
  activo: boolean;
  created_at: string;
  updated_at: string;
}

export interface HealthStatus {
  status: string;
  app: string;
  version: string;
  environment: string;
}

export interface ReadinessStatus {
  status: string;
}
