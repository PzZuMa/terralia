import type { GeometriaDxf } from "@/types/mesa";

// Transformación determinista de la fuente: depende solo de la extensión del
// dibujo, de modo que las mediciones guardadas en píxeles siguen valiendo en
// cada carga. El cliente no recalcula áreas ni longitudes: solo pinta y
// convierte puntos con esta misma transformación.
export const LADO = 4000;
export const PAD = 40;

export interface TransformacionDxf {
  K: number;
  ancho: number;
  alto: number;
  aMundo: (x: number, y: number) => { x: number; y: number };
  metrosPorPx: number | null;
}

export function transformacion(G: GeometriaDxf): TransformacionDxf {
  const e = G.extents;
  const w = Math.max(e.maxX - e.minX, 1e-9);
  const h = Math.max(e.maxY - e.minY, 1e-9);
  const K = (LADO - 2 * PAD) / Math.max(w, h);
  return {
    K,
    ancho: Math.ceil(w * K + 2 * PAD),
    alto: Math.ceil(h * K + 2 * PAD),
    aMundo: (x: number, y: number) => ({
      x: (x - e.minX) * K + PAD,
      y: (e.maxY - y) * K + PAD,
    }),
    metrosPorPx: G.unidades.metrosPorUnidad
      ? G.unidades.metrosPorUnidad / K
      : null,
  };
}

export function renderizar(
  G: GeometriaDxf,
  ocultas: Set<number>,
): { canvas: HTMLCanvasElement; T: TransformacionDxf } {
  const T = transformacion(G);
  const canvas = document.createElement("canvas");
  canvas.width = T.ancho;
  canvas.height = T.alto;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    return { canvas, T };
  }
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.lineWidth = Math.max(1, LADO / 2600);

  for (const trazo of G.geometria) {
    if (ocultas.has(trazo.c)) {
      continue;
    }
    const capa = G.capas[trazo.c];
    ctx.strokeStyle = capa?.color || "#222";
    ctx.beginPath();
    for (let i = 0; i < trazo.p.length; i += 2) {
      const mundo = T.aMundo(trazo.p[i], trazo.p[i + 1]);
      if (i === 0) {
        ctx.moveTo(mundo.x, mundo.y);
      } else {
        ctx.lineTo(mundo.x, mundo.y);
      }
    }
    if (trazo.z) {
      ctx.closePath();
    }
    ctx.stroke();
  }

  ctx.textBaseline = "alphabetic";
  for (const texto of G.textos) {
    if (ocultas.has(texto.c)) {
      continue;
    }
    const px = texto.h * T.K;
    if (px < 3) {
      continue;
    }
    const mundo = T.aMundo(texto.x, texto.y);
    ctx.save();
    ctx.translate(mundo.x, mundo.y);
    ctx.rotate((-(texto.r || 0) * Math.PI) / 180);
    ctx.fillStyle = G.capas[texto.c]?.color || "#222";
    ctx.font = `${px.toFixed(1)}px Helvetica, Arial, sans-serif`;
    ctx.fillText(texto.s.split("\n")[0], 0, 0);
    ctx.restore();
  }

  return { canvas, T };
}
