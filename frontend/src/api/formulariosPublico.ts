import type { TipoFormulario } from "@/data/formularios";

export type { TipoFormulario };

const CLAVES: Record<TipoFormulario, { token: string; empresa: string; cabecera: string }> = {
  diagnostico: {
    token: "terralia_diag_token",
    empresa: "terralia_diag_empresa",
    cabecera: "X-Diag-Session",
  },
  formulario2: {
    token: "terralia_f2_token",
    empresa: "terralia_f2_empresa",
    cabecera: "X-F2-Session",
  },
};

export class ErrorFormulario extends Error {
  status: number;
  codigo: string;

  constructor(status: number, codigo: string) {
    super(codigo);
    this.name = "ErrorFormulario";
    this.status = status;
    this.codigo = codigo;
  }
}

export interface RespuestaDatosFormulario {
  ok: boolean;
  datos: Record<string, unknown>;
  empresa: string;
}

export interface RespuestaLoginFormulario {
  ok: boolean;
  token: string;
  empresa: string;
  rol?: string;
}

export function tokenFormulario(tipo: TipoFormulario): string | null {
  return localStorage.getItem(CLAVES[tipo].token);
}

export function empresaFormulario(tipo: TipoFormulario): string | null {
  return localStorage.getItem(CLAVES[tipo].empresa);
}

export function limpiarFormulario(tipo: TipoFormulario): void {
  localStorage.removeItem(CLAVES[tipo].token);
  localStorage.removeItem(CLAVES[tipo].empresa);
}

function guardarSesion(tipo: TipoFormulario, token: string, empresa: string): void {
  localStorage.setItem(CLAVES[tipo].token, token);
  localStorage.setItem(CLAVES[tipo].empresa, empresa);
}

async function peticion<T>(
  tipo: TipoFormulario,
  ruta: string,
  init: RequestInit = {},
): Promise<T> {
  const cabeceras = new Headers(init.headers);
  cabeceras.set("Content-Type", "application/json");
  const token = tokenFormulario(tipo);
  if (token) {
    cabeceras.set(CLAVES[tipo].cabecera, token);
  }

  let respuesta: Response;
  try {
    respuesta = await fetch(`/api/${ruta}`, { ...init, headers: cabeceras });
  } catch {
    throw new ErrorFormulario(0, "SIN_CONEXION");
  }

  const cuerpo = (await respuesta.json().catch(() => ({}))) as {
    error?: string;
    [clave: string]: unknown;
  };
  if (!respuesta.ok) {
    throw new ErrorFormulario(
      respuesta.status,
      cuerpo.error ?? `HTTP_${respuesta.status}`,
    );
  }
  return cuerpo as T;
}

export async function loginFormulario(
  tipo: TipoFormulario,
  codigo: string,
): Promise<RespuestaLoginFormulario> {
  const cuerpo = await peticion<RespuestaLoginFormulario>(tipo, `${tipo}/login`, {
    method: "POST",
    body: JSON.stringify({ codigo }),
  });
  guardarSesion(tipo, cuerpo.token, cuerpo.empresa);
  return cuerpo;
}

export async function obtenerDatosFormulario(
  tipo: TipoFormulario,
): Promise<RespuestaDatosFormulario> {
  return peticion<RespuestaDatosFormulario>(tipo, `${tipo}/datos`);
}

export async function guardarSeccionFormulario(
  tipo: TipoFormulario,
  seccion: string,
  datos: Record<string, unknown>,
): Promise<{ ok: boolean; completadas: number }> {
  return peticion<{ ok: boolean; completadas: number }>(tipo, `${tipo}/datos`, {
    method: "PUT",
    body: JSON.stringify({ seccion, datos }),
  });
}

export function mensajeFormulario(error: unknown): string {
  if (error instanceof ErrorFormulario) {
    switch (error.codigo) {
      case "CODIGO_DIAG_INVALIDO":
      case "CODIGO_F2_INVALIDO":
        return "Código no válido. Compruébalo carácter a carácter.";
      case "SESION_DIAG_INVALIDA":
      case "SESION_F2_INVALIDA":
        return "La sesión ha caducado. Vuelve a entrar con tu código.";
      case "DIAG_INVALIDO":
      case "F2_INVALIDO":
        return "No se pudo guardar la sección: revisa los datos.";
      case "ITEM_DEMASIADO_GRANDE":
        return "La sección es demasiado grande (máximo 3 MB).";
      case "SIN_CONEXION":
        return "No se pudo contactar con el servidor.";
      default:
        return `No se pudo completar la operación (${error.codigo}).`;
    }
  }
  return "No se pudo completar la operación.";
}
