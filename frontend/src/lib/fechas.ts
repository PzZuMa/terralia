/** Formato único para fechas de auditoría en las tablas de oficina. */
export function fechaHoraCorta(valor: string | null | undefined): string {
  if (!valor) {
    return "—";
  }
  const fecha = new Date(valor);
  if (Number.isNaN(fecha.getTime())) {
    return valor;
  }
  return fecha.toLocaleString("es-ES", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

export function idCorto(valor: string | null | undefined): string {
  return valor ? valor.slice(0, 8) : "—";
}
