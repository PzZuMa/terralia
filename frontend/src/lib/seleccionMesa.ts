import type { Medicion, Punto } from "@/types/mesa";

/**
 * Selección de ítems sobre el lienzo. Es geometría de interacción, no de
 * medición: los valores (longitudes, áreas) los calcula siempre el servidor.
 */

export function dist(a: Punto, b: Punto): number {
  return Math.hypot(b.x - a.x, b.y - a.y);
}

export function puntoEnPoligono(pt: Punto, puntos: Punto[]): boolean {
  let dentro = false;
  for (let i = 0, j = puntos.length - 1; i < puntos.length; j = i++) {
    const a = puntos[i];
    const b = puntos[j];
    if (
      a.y > pt.y !== b.y > pt.y &&
      pt.x < ((b.x - a.x) * (pt.y - a.y)) / (b.y - a.y) + a.x
    ) {
      dentro = !dentro;
    }
  }
  return dentro;
}

export function cercaDeSegmento(
  p: Punto,
  a: Punto,
  b: Punto,
  tolerancia: number,
): boolean {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const largo2 = dx * dx + dy * dy;
  if (largo2 === 0) {
    return dist(p, a) <= tolerancia;
  }
  let t = ((p.x - a.x) * dx + (p.y - a.y) * dy) / largo2;
  t = Math.max(0, Math.min(1, t));
  return (
    dist(p, { x: a.x + t * dx, y: a.y + t * dy }) <= tolerancia
  );
}

export function itemBajoPunto(
  items: Medicion[],
  punto: Punto,
  zoom: number,
): string | null {
  const tolerancia = 10 / zoom;
  for (let indice = items.length - 1; indice >= 0; indice -= 1) {
    const item = items[indice];
    if (item.tipo === "recuento") {
      if (item.puntos.some((p) => dist(p, punto) <= tolerancia * 1.6)) {
        return item.id;
      }
    } else if (item.tipo === "longitud") {
      for (let i = 1; i < item.puntos.length; i += 1) {
        if (
          cercaDeSegmento(
            punto,
            item.puntos[i - 1],
            item.puntos[i],
            tolerancia,
          )
        ) {
          return item.id;
        }
      }
    } else if (
      puntoEnPoligono(punto, item.puntos) ||
      item.puntos.some((p) => dist(p, punto) <= tolerancia)
    ) {
      return item.id;
    }
  }
  return null;
}
