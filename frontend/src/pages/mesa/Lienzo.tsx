import type Konva from "konva";
import type { KonvaEventObject } from "konva/lib/Node";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Circle, Group, Image as KonvaImage, Layer, Line, Rect, Stage, Text } from "react-konva";

import { dist, itemBajoPunto } from "@/lib/seleccionMesa";
import type { Herramienta, Medicion, Punto } from "@/types/mesa";

interface LienzoProps {
  imagen: HTMLImageElement | HTMLCanvasElement | null;
  ancho: number;
  alto: number;
  items: Medicion[];
  seleccion: string | null;
  herramienta: Herramienta;
  onSeleccion: (id: string | null) => void;
  onPunto: (tipo: "lon" | "area" | "recuento", punto: Punto) => void;
  onCerrar: (tipo: "longitud" | "area", puntos: Punto[]) => void;
  onRect: (puntos: Punto[]) => void;
  onCalibrar: (px: number) => void;
}

interface Vista {
  z: number;
  ox: number;
  oy: number;
}

const COLORES: Record<string, string> = {
  longitud: "#2563eb",
  area: "#0f9d76",
  recuento: "#d97706",
  ifc: "#7c3aed",
  bc3: "#be123c",
};

function formatearValor(item: Medicion): string {
  if (item._local) {
    return `${item.etiqueta} · …`;
  }
  const valor = item.valor.toLocaleString("es-ES", {
    maximumFractionDigits: 2,
  });
  return `${item.etiqueta} · ${valor} ${item.unidad}`;
}

function centroide(puntos: Punto[]): Punto {
  if (!puntos.length) {
    return { x: 0, y: 0 };
  }
  return {
    x: puntos.reduce((total, punto) => total + punto.x, 0) / puntos.length,
    y: puntos.reduce((total, punto) => total + punto.y, 0) / puntos.length,
  };
}

function aplanar(puntos: Punto[]): number[] {
  return puntos.flatMap((punto) => [punto.x, punto.y]);
}

export function Lienzo({
  imagen,
  ancho,
  alto,
  items,
  seleccion,
  herramienta,
  onSeleccion,
  onPunto,
  onCerrar,
  onRect,
  onCalibrar,
}: LienzoProps) {
  const contenedorRef = useRef<HTMLDivElement | null>(null);
  const stageRef = useRef<Konva.Stage | null>(null);
  const [tamano, setTamano] = useState({ ancho: 900, alto: 560 });
  const [vista, setVista] = useState<Vista>({ z: 1, ox: 0, oy: 0 });
  const [curso, setCurso] = useState<Punto[]>([]);
  const [calibra, setCalibra] = useState<Punto[]>([]);
  const [cursor, setCursor] = useState<Punto | null>(null);
  const [arrastre, setArrastre] = useState<{ a: Punto; b: Punto } | null>(null);
  const paneandoRef = useRef<{ x: number; y: number } | null>(null);
  const espacioRef = useRef(false);
  const ultimoClickRef = useRef<{ t: number; x: number; y: number } | null>(null);

  const encuadrar = useCallback(() => {
    const margen = 36;
    const z = Math.min(
      (tamano.ancho - margen) / Math.max(1, ancho),
      (tamano.alto - margen) / Math.max(1, alto),
    );
    const ajustada = Math.min(40, Math.max(0.04, z));
    setVista({
      z: ajustada,
      ox: (tamano.ancho - ancho * ajustada) / 2,
      oy: (tamano.alto - alto * ajustada) / 2,
    });
  }, [ancho, alto, tamano.ancho, tamano.alto]);

  useEffect(() => {
    const nodo = contenedorRef.current;
    if (!nodo) {
      return;
    }
    const observador = new ResizeObserver((entradas) => {
      const caja = entradas[0]?.contentRect;
      if (caja) {
        setTamano({
          ancho: Math.max(320, Math.round(caja.width)),
          alto: Math.max(320, Math.round(caja.height)),
        });
      }
    });
    observador.observe(nodo);
    return () => observador.disconnect();
  }, []);

  useEffect(() => {
    const temporizador = window.setTimeout(encuadrar, 0);
    return () => window.clearTimeout(temporizador);
  }, [encuadrar]);

  useEffect(() => {
    const temporizador = window.setTimeout(() => {
      setCurso([]);
      setCalibra([]);
      setArrastre(null);
      setCursor(null);
      ultimoClickRef.current = null;
    }, 0);
    return () => window.clearTimeout(temporizador);
  }, [herramienta]);

  const cerrarFigura = useCallback(() => {
    if (herramienta === "lon" && curso.length >= 2) {
      onCerrar("longitud", curso);
    } else if (herramienta === "area" && curso.length >= 3) {
      onCerrar("area", curso);
    }
    setCurso([]);
  }, [curso, herramienta, onCerrar]);

  useEffect(() => {
    const abajo = (evento: KeyboardEvent) => {
      const destino = evento.target as HTMLElement | null;
      const enFormulario = /INPUT|SELECT|TEXTAREA/.test(destino?.tagName ?? "");
      if (evento.key === " ") {
        espacioRef.current = true;
        if (!enFormulario) {
          evento.preventDefault();
        }
        return;
      }
      if (enFormulario) {
        return;
      }
      if (evento.key === "Escape") {
        setCurso([]);
        setCalibra([]);
        setArrastre(null);
        onSeleccion(null);
        return;
      }
      if (evento.key === "Enter") {
        cerrarFigura();
      }
    };
    const arriba = (evento: KeyboardEvent) => {
      if (evento.key === " ") {
        espacioRef.current = false;
      }
    };
    window.addEventListener("keydown", abajo);
    window.addEventListener("keyup", arriba);
    return () => {
      window.removeEventListener("keydown", abajo);
      window.removeEventListener("keyup", arriba);
    };
  }, [cerrarFigura, onSeleccion]);

  const puntero = useCallback((): { pantalla: Punto; mundo: Punto } | null => {
    const stage = stageRef.current;
    const pos = stage?.getPointerPosition();
    if (!pos) {
      return null;
    }
    return {
      pantalla: pos,
      mundo: {
        x: (pos.x - vista.ox) / vista.z,
        y: (pos.y - vista.oy) / vista.z,
      },
    };
  }, [vista]);

  const alPulsar = (evento: KonvaEventObject<MouseEvent>) => {
    const pos = puntero();
    if (!pos) {
      return;
    }
    if (
      evento.evt.button === 1 ||
      herramienta === "pan" ||
      espacioRef.current
    ) {
      paneandoRef.current = { x: pos.pantalla.x, y: pos.pantalla.y };
      evento.evt.preventDefault();
      return;
    }
    if (evento.evt.button !== 0) {
      return;
    }

    if (herramienta === "lon" || herramienta === "area") {
      const anterior = ultimoClickRef.current;
      if (
        anterior &&
        Date.now() - anterior.t < 350 &&
        Math.hypot(pos.pantalla.x - anterior.x, pos.pantalla.y - anterior.y) < 6
      ) {
        ultimoClickRef.current = null;
        cerrarFigura();
        return;
      }
      ultimoClickRef.current = {
        t: Date.now(),
        x: pos.pantalla.x,
        y: pos.pantalla.y,
      };
      setCurso((puntos) => [
        ...puntos,
        {
          x:
            puntos.length &&
            Math.abs(pos.mundo.x - puntos[puntos.length - 1].x) < 8 / vista.z &&
            Math.abs(pos.mundo.y - puntos[puntos.length - 1].y) >= 8 / vista.z
              ? puntos[puntos.length - 1].x
              : pos.mundo.x,
          y:
            puntos.length &&
            Math.abs(pos.mundo.y - puntos[puntos.length - 1].y) < 8 / vista.z &&
            Math.abs(pos.mundo.x - puntos[puntos.length - 1].x) >= 8 / vista.z
              ? puntos[puntos.length - 1].y
              : pos.mundo.y,
        },
      ]);
      return;
    }
    if (herramienta === "rect") {
      setArrastre({ a: pos.mundo, b: pos.mundo });
      return;
    }
    if (herramienta === "sel") {
      onSeleccion(itemBajoPunto(items, pos.mundo, vista.z));
      return;
    }
    if (herramienta === "calibrar") {
      if (calibra.length === 1) {
        onCalibrar(dist(calibra[0], pos.mundo));
        setCalibra([]);
      } else {
        setCalibra([pos.mundo]);
      }
      return;
    }
    if (herramienta === "recuento") {
      onPunto("recuento", pos.mundo);
    }
  };

  const alMover = (evento: KonvaEventObject<MouseEvent>) => {
    const pos = puntero();
    if (!pos) {
      return;
    }
    if (paneandoRef.current) {
      const anterior = paneandoRef.current;
      setVista((actual) => ({
        ...actual,
        ox: actual.ox + (pos.pantalla.x - anterior.x),
        oy: actual.oy + (pos.pantalla.y - anterior.y),
      }));
      paneandoRef.current = { x: pos.pantalla.x, y: pos.pantalla.y };
      return;
    }
    if (arrastre) {
      setArrastre({ a: arrastre.a, b: pos.mundo });
    }
    if (curso.length || calibra.length || arrastre) {
      setCursor(pos.mundo);
    }
    evento.evt.preventDefault?.();
  };

  const alSoltar = () => {
    if (paneandoRef.current) {
      paneandoRef.current = null;
      return;
    }
    if (!arrastre) {
      return;
    }
    const { a, b } = arrastre;
    setArrastre(null);
    if (dist(a, b) * vista.z > 8) {
      const minX = Math.min(a.x, b.x);
      const maxX = Math.max(a.x, b.x);
      const minY = Math.min(a.y, b.y);
      const maxY = Math.max(a.y, b.y);
      onRect([
        { x: minX, y: minY },
        { x: maxX, y: minY },
        { x: maxX, y: maxY },
        { x: minX, y: maxY },
      ]);
    }
  };

  const alRodar = (evento: KonvaEventObject<WheelEvent>) => {
    evento.evt.preventDefault();
    const stage = stageRef.current;
    const pos = stage?.getPointerPosition();
    if (!pos) {
      return;
    }
    const factor = Math.exp(-evento.evt.deltaY * 0.0016);
    setVista((actual) => {
      const z = Math.min(40, Math.max(0.04, actual.z * factor));
      return {
        z,
        ox: pos.x - ((pos.x - actual.ox) * z) / actual.z,
        oy: pos.y - ((pos.y - actual.oy) * z) / actual.z,
      };
    });
  };

  const alMenuContexto = (evento: KonvaEventObject<PointerEvent>) => {
    evento.evt.preventDefault();
    if (curso.length) {
      setCurso((puntos) => puntos.slice(0, -1));
    } else if (calibra.length) {
      setCalibra((puntos) => puntos.slice(0, -1));
    }
  };

  const estiloCursor = useMemo(() => {
    if (herramienta === "pan") {
      return "grab";
    }
    if (herramienta === "sel") {
      return "default";
    }
    return "crosshair";
  }, [herramienta]);

  const puntosCurso = cursor ? [...curso, cursor] : curso;
  const calibraVisible = cursor && calibra.length === 1 ? [...calibra, cursor] : calibra;

  return (
    <div
      ref={contenedorRef}
      data-testid="mesa-canvas"
      className="relative h-[clamp(360px,62dvh,760px)] w-full overflow-hidden rounded-lg border border-slate-200 bg-white"
      style={{ cursor: estiloCursor }}
    >
      <Stage
        ref={stageRef}
        width={tamano.ancho}
        height={tamano.alto}
        scaleX={vista.z}
        scaleY={vista.z}
        x={vista.ox}
        y={vista.oy}
        onMouseDown={alPulsar}
        onMouseMove={alMover}
        onMouseUp={alSoltar}
        onMouseLeave={alSoltar}
        onWheel={alRodar}
        onContextMenu={alMenuContexto}
      >
        <Layer listening={false}>
          {imagen ? (
            <KonvaImage image={imagen} width={ancho} height={alto} />
          ) : (
            <Rect x={0} y={0} width={ancho} height={alto} fill="#f8fafc" />
          )}
        </Layer>

        <Layer listening={false}>
          {items.map((item) => {
            const color = COLORES[item.tipo] ?? "#475569";
            const destacado = item.id === seleccion;
            const grosor = (destacado ? 3 : 2) / vista.z;
            const radio = (destacado ? 5 : 4) / vista.z;
            const ancla =
              item.tipo === "recuento"
                ? item.puntos[item.puntos.length - 1]
                : item.tipo === "area"
                  ? centroide(item.puntos)
                  : item.puntos[0];
            return (
              <Group key={item.id}>
                {item.tipo === "longitud" && (
                  <Line
                    points={aplanar(item.puntos)}
                    stroke={destacado ? "#0f172a" : color}
                    strokeWidth={grosor}
                  />
                )}
                {item.tipo === "area" && (
                  <Line
                    points={aplanar(item.puntos)}
                    closed
                    fill={color}
                    opacity={0.14}
                    stroke={destacado ? "#0f172a" : color}
                    strokeWidth={grosor}
                  />
                )}
                {item.tipo !== "ifc" &&
                  item.tipo !== "bc3" &&
                  item.puntos.map((punto, indice) => (
                    <Circle
                      key={`${item.id}-${indice}`}
                      x={punto.x}
                      y={punto.y}
                      radius={radio}
                      fill={color}
                      stroke="#0f172a"
                      strokeWidth={1 / vista.z}
                    />
                  ))}
                {item.tipo === "recuento" &&
                  item.puntos.map((punto, indice) => (
                    <Text
                      key={`${item.id}-n-${indice}`}
                      x={punto.x - 4 / vista.z}
                      y={punto.y - 4 / vista.z}
                      text={String(indice + 1)}
                      fontSize={11 / vista.z}
                      fill="#0f172a"
                    />
                  ))}
                {ancla && (
                  <Text
                    x={ancla.x + 8 / vista.z}
                    y={ancla.y - 16 / vista.z}
                    text={formatearValor(item)}
                    fontSize={12 / vista.z}
                    fill={destacado ? "#0f172a" : color}
                    fontStyle={destacado ? "bold" : "normal"}
                  />
                )}
              </Group>
            );
          })}

          {curso.length > 0 && (
            <Line
              points={aplanar(puntosCurso)}
              closed={herramienta === "area" && curso.length >= 3}
              stroke="#0ea5e9"
              strokeWidth={1.6 / vista.z}
              dash={[6 / vista.z, 4 / vista.z]}
            />
          )}
          {calibraVisible.length > 0 && (
            <Line
              points={aplanar(calibraVisible)}
              stroke="#db2777"
              strokeWidth={1.6 / vista.z}
              dash={[6 / vista.z, 4 / vista.z]}
            />
          )}
          {calibra.map((punto, indice) => (
            <Circle
              key={`cal-${indice}`}
              x={punto.x}
              y={punto.y}
              radius={4 / vista.z}
              fill="#db2777"
            />
          ))}
          {arrastre && (
            <Rect
              x={Math.min(arrastre.a.x, arrastre.b.x)}
              y={Math.min(arrastre.a.y, arrastre.b.y)}
              width={Math.abs(arrastre.b.x - arrastre.a.x)}
              height={Math.abs(arrastre.b.y - arrastre.a.y)}
              stroke="#0f9d76"
              strokeWidth={1.4 / vista.z}
              dash={[4 / vista.z, 3 / vista.z]}
            />
          )}
        </Layer>
      </Stage>

      {!imagen && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-6">
          <div className="max-w-xs rounded-lg border border-borde bg-panel/90 px-4 py-3 text-center shadow-sm">
            <p className="text-xs font-medium text-tinta">Sin plano cargado</p>
            <p className="mt-1 text-[11px] leading-5 text-tinta-3">
              Puedes medir igualmente sobre el lienzo. El estado del plano se
              muestra en la barra superior.
            </p>
          </div>
        </div>
      )}

      {herramienta !== "sel" && herramienta !== "pan" && (
        <div className="pointer-events-none absolute left-1/2 top-3 -translate-x-1/2 rounded-full bg-slate-950/80 px-3 py-1 text-[11px] font-medium text-white shadow">
          {herramienta === "calibrar"
            ? "Marca dos puntos para calibrar la escala"
            : "Clic para añadir puntos · Enter para cerrar · Esc para cancelar"}
        </div>
      )}
    </div>
  );
}
