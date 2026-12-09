export function estaActiva(
  ultimaActividad: string | null,
  ahora: number = Date.now(),
): boolean {
  if (!ultimaActividad) {
    return false;
  }
  const instante = Date.parse(ultimaActividad);
  return Number.isFinite(instante) && ahora - instante < 10 * 60 * 1000;
}

export function fechaHora(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const fecha = new Date(iso);
  return Number.isNaN(fecha.getTime())
    ? iso
    : fecha.toLocaleString("es-ES", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      });
}
