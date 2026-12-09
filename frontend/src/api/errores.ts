import axios from "axios";

export function mensajeError(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const datos = error.response?.data as
      | { error?: string; detail?: unknown }
      | undefined;
    if (datos?.error) {
      return datos.error;
    }
    if (Array.isArray(datos?.detail)) {
      return "Revisa los campos obligatorios y los valores numéricos.";
    }
    if (typeof datos?.detail === "string") {
      return datos.detail;
    }
  }
  return "No se pudo completar la operación.";
}

const MENSAJES_PLATAFORMA: Record<string, string> = {
  ESTUDIO_YA_EXISTE: "Ya existe un estudio con ese código.",
  USUARIO_YA_EXISTE: "Ya existe un usuario con ese email.",
  ESTUDIO_NO_EXISTE: "El estudio no existe.",
  USUARIO_NO_EXISTE: "El usuario no existe.",
  ADMIN_NO_EXISTE: "El administrador de plataforma no existe.",
  ROL_INVALIDO: "El rol indicado no es válido.",
  ASIENTO_REQUERIDO: "El usuario debe pertenecer a un estudio.",
  CUENTA_PLATAFORMA_NO_ASIGNABLE:
    "Una cuenta de plataforma no se puede asignar a un estudio.",
  USUARIO_NO_GESTIONABLE:
    "Los usuarios con rol Gestor se gestionan desde plataforma.",
  USUARIO_CON_DEPENDENCIAS:
    "No se pudo borrar el usuario porque quedan datos dependientes.",
  ULTIMO_ADMIN_PLATAFORMA:
    "No se puede dejar la plataforma sin ningún administrador activo.",
  NO_PUEDES_BORRARTE: "No puedes borrar la cuenta con la que estás conectado.",
  CODIGO_NO_GENERADO:
    "No se pudo generar un código único. Inténtalo de nuevo.",
  CONFIRMACION_INCORRECTA:
    "El código de confirmación no coincide con el estudio.",
  ESTUDIO_CON_DEPENDENCIAS:
    "No se pudo borrar el estudio porque quedan datos dependientes.",
  ASIENTO_INACTIVO: "El estudio está inactivo y sus usuarios no pueden operar.",
  ESTUDIO_SIN_CAMBIOS: "Indica al menos un cambio del estudio.",
  USUARIO_SIN_CAMBIOS: "Indica al menos un cambio del usuario.",
  PASSWORD_ACTUAL_INCORRECTA: "La contraseña actual no es correcta.",
  PASSWORD_SIN_CAMBIOS: "La contraseña nueva debe ser distinta de la actual.",
};

/** Mensaje claro para los errores estables del backoffice de plataforma. */
export function mensajeErrorPlataforma(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const datos = error.response?.data as
      | { error?: string; detail?: unknown }
      | undefined;
    if (datos?.error) {
      return MENSAJES_PLATAFORMA[datos.error] ?? datos.error;
    }
    if (Array.isArray(datos?.detail)) {
      return "Revisa los campos: la contraseña debe tener entre 12 caracteres y 72 bytes.";
    }
    if (typeof datos?.detail === "string") {
      return datos.detail;
    }
  }
  return "No se pudo completar la operación.";
}
