import { ArrowLeft, Box, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

import {
  crearProyectoBcf,
  crearTopicBcf,
  crearViewpointBcf,
  geometriaBcf,
} from "@/api/bcf";
import { mensajeError } from "@/api/errores";

const MENSAJES: Record<string, string> = {
  BCF_NO_CONFIGURADO:
    "BCF no configurado: el sidecar obra-bcf-core es opcional (503 BCF_NO_CONFIGURADO). No se simula geometría.",
  BCF_NO_DISPONIBLE:
    "El sidecar BIM no responde ahora mismo (503 BCF_NO_DISPONIBLE). No se simula geometría.",
  MODELO_NO_ENCONTRADO: "El modelo no está registrado para tu asiento.",
};

const PALETA = [
  0x4da3ff, 0x2fbf9b, 0xf0b429, 0xe58ce5, 0xff8c66, 0x9dc44d, 0x66c7ff,
  0xc7a4ff,
];

function colorDeClase(clase: string): number {
  let semilla = 7;
  for (const caracter of clase) {
    semilla = (semilla * 31 + caracter.charCodeAt(0)) >>> 0;
  }
  return PALETA[semilla % PALETA.length];
}

interface Seleccion {
  guid: string;
  ifc_class: string;
  name: string;
}

interface EscenaVisor {
  renderer: THREE.WebGLRenderer;
  escena: THREE.Scene;
  camara: THREE.PerspectiveCamera;
  controles: OrbitControls;
  grupo: THREE.Group;
  seleccionar: (malla: THREE.Mesh | null) => void;
}

/**
 * Visor 3D de solo geometría triangular. El IFC original no se descarga al
 * cliente: pide ``/api/bcf/ifc/models/{id}/geometry`` al proxy y pinta los
 * triángulos con three.js empaquetado por Vite (sin CDN). Sin sidecar muestra
 * el 503 y no dibuja nada.
 */
export default function VisorBcf() {
  const [parametros] = useSearchParams();
  const modelo = parametros.get("modelo") ?? "";
  const obra = parametros.get("obra") ?? "";
  const contenedor = useRef<HTMLDivElement>(null);
  const escenaRef = useRef<EscenaVisor | null>(null);
  const [clases, setClases] = useState<string[]>([]);
  const [ocultas, setOcultas] = useState<Set<string>>(new Set());
  const [seleccion, setSeleccion] = useState<Seleccion | null>(null);
  const [eje, setEje] = useState("z");
  const [rango, setRango] = useState(2);
  const [titulo, setTitulo] = useState("");
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [creando, setCreando] = useState(false);

  const geometria = useQuery({
    queryKey: ["bcf-geometry", modelo],
    queryFn: () => geometriaBcf(modelo),
    enabled: Boolean(modelo),
    retry: false,
  });

  useEffect(() => {
    if (!geometria.data || !contenedor.current) {
      return;
    }
    const nodo = contenedor.current;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(nodo.clientWidth, nodo.clientHeight, false);
    renderer.localClippingEnabled = true;
    renderer.domElement.dataset.testid = "visor-canvas";
    nodo.appendChild(renderer.domElement);

    const escena = new THREE.Scene();
    escena.background = new THREE.Color(0xf7f9fb);
    const camara = new THREE.PerspectiveCamera(
      50,
      nodo.clientWidth / Math.max(nodo.clientHeight, 1),
      0.1,
      2000,
    );
    camara.position.set(18, 14, 18);
    const controles = new OrbitControls(camara, renderer.domElement);
    controles.enableDamping = true;
    escena.add(new THREE.HemisphereLight(0xffffff, 0xb0b8c0, 1.15));
    const sol = new THREE.DirectionalLight(0xffffff, 1.5);
    sol.position.set(20, 30, 10);
    escena.add(sol);

    const grupo = new THREE.Group();
    const materiales = new Map<string, THREE.MeshLambertMaterial>();
    const materialDe = (clase: string) => {
      if (!materiales.has(clase)) {
        materiales.set(
          clase,
          new THREE.MeshLambertMaterial({ color: colorDeClase(clase) }),
        );
      }
      return materiales.get(clase)!;
    };

    for (const elemento of geometria.data.elements) {
      const buffer = new THREE.BufferGeometry();
      buffer.setAttribute(
        "position",
        new THREE.BufferAttribute(new Float32Array(elemento.verts), 3),
      );
      buffer.setIndex(elemento.idx);
      buffer.computeVertexNormals();
      const malla = new THREE.Mesh(
        buffer,
        materialDe(elemento.ifc_class || "—"),
      );
      malla.userData = {
        guid: elemento.guid ?? "",
        ifc_class: elemento.ifc_class || "—",
        name: elemento.name ?? "",
      };
      grupo.add(malla);
    }
    escena.add(grupo);

    const caja = new THREE.Box3().setFromObject(grupo);
    const centro = caja.getCenter(new THREE.Vector3());
    const tamano = caja.getSize(new THREE.Vector3()).length() || 1;
    camara.position.copy(centro).add(new THREE.Vector3(tamano, tamano * 0.7, tamano));
    camara.near = tamano / 100;
    camara.far = tamano * 20;
    camara.updateProjectionMatrix();
    controles.target.copy(centro);

    let seleccionado: THREE.Mesh | null = null;
    const seleccionar = (malla: THREE.Mesh | null) => {
      if (seleccionado) {
        const clase = String(seleccionado.userData.ifc_class ?? "—");
        seleccionado.material = materialDe(clase);
      }
      seleccionado = malla;
      if (!malla) {
        setSeleccion(null);
        return;
      }
      const clase = String(malla.userData.ifc_class ?? "—");
      const material = materialDe(clase).clone();
      material.color = new THREE.Color(0xffa726);
      material.emissive = new THREE.Color(0x5a2d00);
      malla.material = material;
      const datos: Seleccion = {
        guid: String(malla.userData.guid ?? ""),
        ifc_class: clase,
        name: String(malla.userData.name ?? ""),
      };
      setSeleccion(datos);
      setTitulo(
        `Revisión ${datos.ifc_class}${datos.name ? ` · ${datos.name}` : ""}`,
      );
    };

    const rayo = new THREE.Raycaster();
    const puntero = new THREE.Vector2();
    let abajo: { x: number; y: number } | null = null;
    const alBajar = (evento: PointerEvent) => {
      abajo = { x: evento.clientX, y: evento.clientY };
    };
    const alSoltar = (evento: PointerEvent) => {
      if (!abajo || Math.hypot(evento.clientX - abajo.x, evento.clientY - abajo.y) > 4) {
        return;
      }
      const rect = renderer.domElement.getBoundingClientRect();
      puntero.x = ((evento.clientX - rect.left) / rect.width) * 2 - 1;
      puntero.y = -((evento.clientY - rect.top) / rect.height) * 2 + 1;
      rayo.setFromCamera(puntero, camara);
      const golpe = rayo.intersectObjects(grupo.children, false)[0];
      seleccionar(golpe ? (golpe.object as THREE.Mesh) : null);
    };
    renderer.domElement.addEventListener("pointerdown", alBajar);
    renderer.domElement.addEventListener("pointerup", alSoltar);

    const redimensionar = () => {
      const ancho = nodo.clientWidth;
      const alto = nodo.clientHeight;
      if (!ancho || !alto) {
        return;
      }
      renderer.setSize(ancho, alto, false);
      camara.aspect = ancho / alto;
      camara.updateProjectionMatrix();
    };
    window.addEventListener("resize", redimensionar);

    let frame = 0;
    const animar = () => {
      frame = requestAnimationFrame(animar);
      controles.update();
      renderer.render(escena, camara);
    };
    animar();

    escenaRef.current = {
      renderer,
      escena,
      camara,
      controles,
      grupo,
      seleccionar,
    };
    setClases(
      [...new Set(geometria.data.elements.map((elemento) => elemento.ifc_class))].sort(),
    );
    setOcultas(new Set());

    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", redimensionar);
      renderer.domElement.removeEventListener("pointerdown", alBajar);
      renderer.domElement.removeEventListener("pointerup", alSoltar);
      escenaRef.current = null;
      controles.dispose();
      grupo.traverse((objeto) => {
        const malla = objeto as THREE.Mesh;
        malla.geometry?.dispose?.();
      });
      materiales.forEach((material) => material.dispose());
      renderer.dispose();
      if (renderer.domElement.parentElement === nodo) {
        nodo.removeChild(renderer.domElement);
      }
    };
  }, [geometria.data]);

  useEffect(() => {
    const escena = escenaRef.current;
    if (!escena) {
      return;
    }
    for (const objeto of escena.grupo.children) {
      const malla = objeto as THREE.Mesh;
      const clase = String(malla.userData.ifc_class ?? "—");
      // Three.js es un sistema externo: la mutación de la escena es el efecto.
      // eslint-disable-next-line react-hooks/immutability
      malla.visible = !ocultas.has(clase);
    }
  }, [ocultas]);

  useEffect(() => {
    const escena = escenaRef.current;
    if (!escena) {
      return;
    }
    if (rango >= 1.99) {
      escena.renderer.clippingPlanes = [];
      return;
    }
    const caja = new THREE.Box3().setFromObject(escena.grupo);
    const tamano = caja.getSize(new THREE.Vector3());
    let normal: THREE.Vector3;
    let constante: number;
    if (eje === "z") {
      normal = new THREE.Vector3(0, 0, -1);
      constante = caja.min.z + tamano.z * rango;
    } else if (eje === "x") {
      normal = new THREE.Vector3(-1, 0, 0);
      constante = caja.min.x + tamano.x * rango;
    } else {
      normal = new THREE.Vector3(0, -1, 0);
      constante = caja.min.y + tamano.y * rango;
    }
    escena.renderer.clippingPlanes = [new THREE.Plane(normal, constante)];
  }, [eje, rango, geometria.data]);

  const alternarClase = (clase: string) => {
    const nuevo = new Set(ocultas);
    if (nuevo.has(clase)) {
      nuevo.delete(clase);
    } else {
      nuevo.add(clase);
    }
    setOcultas(nuevo);
  };

  const crearIncidencia = async () => {
    const escena = escenaRef.current;
    if (!obra || !seleccion || !escena) {
      setMensaje("Selecciona un elemento y abre el visor desde una obra.");
      return;
    }
    setCreando(true);
    setMensaje(null);
    try {
      try {
        await crearProyectoBcf(obra, `Obra ${obra.slice(0, 8)}`);
      } catch {
        // El proyecto puede existir ya; el topic se crea igualmente.
      }
      const topic = await crearTopicBcf(obra, {
        title: titulo.trim() || `Revisión ${seleccion.ifc_class}`,
        ifc_model_id: modelo,
        creation_author: "visor3d",
        description: `Elemento ${seleccion.ifc_class}${
          seleccion.name ? ` · ${seleccion.name}` : ""
        } · GUID ${seleccion.guid}`,
      });
      const direccion = new THREE.Vector3();
      escena.camara.getWorldDirection(direccion);
      await crearViewpointBcf(obra, topic.guid, {
        viewpoint_name: "visor3d",
        selection: [{ ifc_guid: seleccion.guid }],
        perspective_camera: {
          camera_view_point: {
            x: escena.camara.position.x,
            y: escena.camara.position.y,
            z: escena.camara.position.z,
          },
          camera_direction: {
            x: direccion.x,
            y: direccion.y,
            z: direccion.z,
          },
        },
      });
      setMensaje(`Incidencia creada: ${topic.guid}.`);
    } catch (fallo) {
      const codigo = mensajeError(fallo);
      setMensaje(MENSAJES[codigo] ?? `No se pudo crear la incidencia (${codigo}).`);
    } finally {
      setCreando(false);
    }
  };

  const errorCodigo =
    geometria.isError ? mensajeError(geometria.error) : null;
  const errorTexto = errorCodigo
    ? (MENSAJES[errorCodigo] ??
      `No se pudo traer la geometría del modelo (${errorCodigo}).`)
    : null;

  return (
    <div data-testid="visor-bcf" className="flex min-h-screen flex-col bg-slate-50">
      <header className="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-white px-4 py-2">
        <Link
          to="/oficina/mesa"
          className="inline-flex items-center gap-1 rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Volver a la mesa
        </Link>
        <span className="inline-flex items-center gap-1 text-sm font-semibold text-slate-950">
          <Box className="h-4 w-4" />
          Visor 3D BCF
        </span>
        <span data-testid="visor-estado" className="text-xs text-slate-600">
          {!modelo
            ? "Falta el parámetro ?modelo=<id>."
            : geometria.isLoading
              ? "Cargando geometría del sidecar…"
              : errorTexto
                ? errorTexto
                : geometria.data
                  ? `modelo ${geometria.data.model_id} · ${geometria.data.schema} · ${geometria.data.elementos} elementos · ${geometria.data.triangulos} triángulos`
                  : "Sin geometría."}
        </span>
        {geometria.data && (
          <span
            data-testid="visor-listo"
            className="rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-800"
          >
            geometría real del sidecar
          </span>
        )}
      </header>

      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-1 flex-col">
          {geometria.data && (
            <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 bg-white px-3 py-2 text-xs">
              <span className="font-medium text-slate-600">Clases:</span>
              <div data-testid="visor-filtros" className="flex flex-wrap gap-1">
                {clases.map((clase) => (
                  <button
                    key={clase}
                    type="button"
                    onClick={() => alternarClase(clase)}
                    className={`rounded-full border px-2 py-0.5 ${
                      ocultas.has(clase)
                        ? "border-slate-200 text-slate-400 line-through"
                        : "border-slate-400 text-slate-700"
                    }`}
                  >
                    {clase}
                  </button>
                ))}
              </div>
              <span className="ml-2 text-slate-500">sección</span>
              <select
                aria-label="Eje de sección"
                value={eje}
                onChange={(evento) => setEje(evento.target.value)}
                className="rounded border border-slate-300 px-1 py-0.5"
              >
                <option value="z">Z (planta)</option>
                <option value="x">X</option>
                <option value="y">Y</option>
              </select>
              <input
                aria-label="Rango de sección"
                type="range"
                min="-0.5"
                max="2"
                step="0.01"
                value={rango}
                onChange={(evento) => setRango(Number(evento.target.value))}
                className="max-w-48 flex-1"
              />
            </div>
          )}
          {errorTexto ? (
            <div className="flex flex-1 items-center justify-center p-8">
              <p
                data-testid="visor-error"
                className="max-w-md rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900"
              >
                {errorTexto}
              </p>
            </div>
          ) : (
            <div ref={contenedor} className="min-h-[480px] flex-1" />
          )}
        </div>

        <aside className="w-80 shrink-0 overflow-y-auto border-l border-slate-200 bg-white p-3 text-xs">
          <h2 className="text-sm font-semibold text-slate-950">Elemento</h2>
          {seleccion ? (
            <div data-testid="visor-seleccion" className="mt-2 space-y-1">
              <p className="font-medium text-slate-900">{seleccion.ifc_class}</p>
              {seleccion.name && <p className="text-slate-600">{seleccion.name}</p>}
              <p className="font-mono text-[10px] text-slate-500">
                GUID {seleccion.guid}
              </p>
            </div>
          ) : (
            <p className="mt-2 text-slate-500">
              Haz clic sobre un elemento del modelo. Arrastra para orbitar y usa
              la rueda para el zoom.
            </p>
          )}

          {seleccion && obra && (
            <div className="mt-4 space-y-2 border-t border-slate-200 pt-3">
              <h3 className="font-semibold text-slate-800">Abrir incidencia BCF</h3>
              <input
                aria-label="Título de la incidencia"
                value={titulo}
                onChange={(evento) => setTitulo(evento.target.value)}
                className="w-full rounded border border-slate-300 px-2 py-1"
              />
              <button
                type="button"
                data-testid="visor-crear-incidencia"
                onClick={() => void crearIncidencia()}
                disabled={creando}
                className="inline-flex w-full items-center justify-center gap-1 rounded bg-slate-900 px-2 py-1.5 font-medium text-white disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
                {creando ? "Creando…" : "Crear incidencia"}
              </button>
            </div>
          )}

          {mensaje && (
            <p
              role="status"
              data-testid="visor-mensaje"
              className="mt-3 text-slate-700"
            >
              {mensaje}
            </p>
          )}

          <p className="mt-4 border-t border-slate-200 pt-3 text-[11px] text-slate-500">
            Geometría triangular servida por el proxy BCF: el IFC original no se
            descarga al navegador. Las incidencias se registran en BCF 3.0.
          </p>
        </aside>
      </div>
    </div>
  );
}
