export interface Estudio {
  id: string;
  codigo: string;
  nombre: string;
  activo: boolean;
  created_at: string;
  updated_at: string;
  usuarios: number;
  usuarios_activos: number;
}

export interface UsuarioPlataforma {
  id: string;
  email: string;
  codigo: string | null;
  full_name: string;
  role: string;
  is_active: boolean;
  asiento_id: string;
  asiento_codigo: string;
  last_login: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdminPlataforma {
  id: string;
  email: string;
  codigo: string | null;
  full_name: string;
  role: "platform_admin";
  is_active: boolean;
  asiento_id: null;
  asiento_codigo: null;
  last_login: string | null;
  created_at: string;
  updated_at: string;
}

export interface EstadoPlataforma {
  ok: boolean;
  app: string;
  version: string;
  entorno: string;
  salud: string;
  asientos: { total: number; activos: number };
  usuarios: { total: number; activos: number; plataforma: number };
  ledger: { eventos: number; ok: boolean; roto_en: number | null };
}

export interface SeccionBorradoEstudio {
  tabla: string;
  etiqueta: string;
  cantidad: number;
}

export interface BorradoEstudio {
  id: string;
  codigo: string;
  nombre: string;
  usuarios: number;
  total_registros: number;
  secciones: SeccionBorradoEstudio[];
  auditoria_eventos: number;
}

export interface GestorNuevo {
  email: string;
  full_name: string;
  password: string;
}

export interface NuevoEstudio {
  codigo?: string;
  nombre: string;
  gestor?: GestorNuevo;
}

export interface NuevoUsuario {
  email: string;
  full_name: string;
  password: string;
  role: string;
}

export interface NuevoAdminPlataforma {
  email: string;
  full_name: string;
  password: string;
}

export interface CambiosAdmin {
  full_name?: string;
  is_active?: boolean;
}

export interface CambiosEstudio {
  nombre?: string;
  activo?: boolean;
}

export interface CambiosUsuario {
  full_name?: string;
  role?: string;
  is_active?: boolean;
}

export interface FiltrosUsuarios {
  q?: string;
  asiento_id?: string;
  activo?: boolean;
}

export interface EventoAuditoria {
  seq: number;
  t: string;
  evento: "intent" | "result" | string;
  metodo: string;
  ruta: string;
  estado: number | null;
  modulo: string | null;
  asiento_id: string | null;
  asiento_codigo: string | null;
  asiento_nombre: string | null;
  actor_id: string | null;
  actor_email: string | null;
  actor_nombre: string | null;
  actor_tipo: "estudio" | "plataforma" | null;
}

export interface RespuestaAuditoria {
  ok: boolean;
  total: number;
  eventos: EventoAuditoria[];
  modulos: string[];
}

export interface FiltrosAuditoria {
  estudio_id?: string;
  sin_asiento?: boolean;
  actor_id?: string;
  modulo?: string;
  metodo?: string;
  evento?: string;
  resultado?: "ok" | "error";
  desde?: string;
  hasta?: string;
  q?: string;
  limite?: number;
  offset?: number;
}
