import { Box, Download, Hammer, View } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { subirModeloBcf } from "@/api/bcf";
import {
  descargarModeloFreecad,
  generarModeloFreecad,
} from "@/api/cad";
import { mensajeError } from "@/api/errores";
import type {
  EstadoCad,
  InformeFreecad,
  Medicion,
  PartidaImportada,
} from "@/types/mesa";

interface PanelFreecadProps {
  proyectoId: string;
  nombre: string;
  escala: number | null;
  items: Medicion[];
  estado: EstadoCad | undefined;
  onVolumenes: (partidas: PartidaImportada[]) => void;
}

const MENSAJES: Record<string, string> = {
  FREECAD_NO_DISPONIBLE:
    "FreeCAD no está instalado en el servidor (501): el resto de la mesa sigue funcionando.",
  ESCALA_NO_CALIBRADA:
    "Calibra antes la escala o corrige las unidades del DXF: sin metros no hay modelo BIM.",
  SIN_PARTIDAS:
    "No hay mediciones dibujadas que convertir (las partidas IFC no tienen geometría).",
  PARAMETROS_INVALIDOS:
    "Parámetros fuera de rango: grosor 0,02–2 m · altura 0,1–30 m · canto 0,02–2 m.",
  FREECAD_FALLO: "FreeCAD no pudo generar el modelo.",
};

const MENSAJES_BCF: Record<string, string> = {
  BCF_NO_CONFIGURADO:
    "Ver en 3D necesita el sidecar BIM (obra-bcf-core), que no está configurado (503 BCF_NO_CONFIGURADO).",
  BCF_NO_DISPONIBLE:
    "El sidecar BIM no responde ahora mismo (503 BCF_NO_DISPONIBLE).",
  MODELO_NO_ENCONTRADO: "El sidecar no reconoce el modelo subido.",
};

function numero(valor: string, defecto: number): number {
  const convertido = Number(valor);
  return Number.isFinite(convertido) && convertido > 0 ? convertido : defecto;
}

function formatear(n: number, decimales = 2): string {
  return n.toLocaleString("es-ES", { maximumFractionDigits: decimales });
}

export function PanelFreecad({
  proyectoId,
  nombre,
  escala,
  items,
  estado,
  onVolumenes,
}: PanelFreecadProps) {
  const navegar = useNavigate();
  const [grosor, setGrosor] = useState("0.30");
  const [altura, setAltura] = useState("3.00");
  const [canto, setCanto] = useState("0.30");
  const [generando, setGenerando] = useState(false);
  const [modelo, setModelo] = useState<{ id: string; informe: InformeFreecad } | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [mensajeBcf, setMensajeBcf] = useState<string | null>(null);
  const [subiendo3d, setSubiendo3d] = useState(false);

  const disponible = Boolean(estado?.freecad.disponible);

  const generar = async () => {
    setError(null);
    setAviso(null);
    if (!escala) {
      setError(MENSAJES.ESCALA_NO_CALIBRADA);
      return;
    }
    const dibujadas = items.filter(
      (item) => item.tipo !== "ifc" && item.puntos.length >= 2,
    );
    if (!dibujadas.length) {
      setError(MENSAJES.SIN_PARTIDAS);
      return;
    }
    setGenerando(true);
    try {
      const respuesta = await generarModeloFreecad({
        nombre,
        escala,
        items: dibujadas.map((item) => ({
          id: item.id,
          tipo: item.tipo,
          etiqueta: item.etiqueta,
          puntos: item.puntos,
        })),
        parametros: {
          grosorMuro: numero(grosor, 0.3),
          alturaMuro: numero(altura, 3),
          cantoLosa: numero(canto, 0.3),
        },
      });
      setModelo({ id: respuesta.id, informe: respuesta.informe });
      setAviso("Modelo generado.");
    } catch (fallo) {
      const codigo = mensajeError(fallo);
      setError(MENSAJES[codigo] ?? codigo);
    } finally {
      setGenerando(false);
    }
  };

  const descargar = async (fichero: string) => {
    if (!modelo) {
      return;
    }
    try {
      const blob = await descargarModeloFreecad(modelo.id, fichero);
      const url = URL.createObjectURL(blob);
      const enlace = document.createElement("a");
      enlace.href = url;
      enlace.download = fichero;
      document.body.appendChild(enlace);
      enlace.click();
      enlace.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 4000);
    } catch {
      setError("No se pudo descargar el modelo.");
    }
  };

  const verEn3D = async () => {
    if (!modelo) {
      return;
    }
    setMensajeBcf(null);
    setSubiendo3d(true);
    try {
      const blob = await descargarModeloFreecad(modelo.id, "modelo.ifc");
      const subido = await subirModeloBcf(
        new File([blob], "terralia.ifc", { type: "application/x-step" }),
        "terralia.ifc",
      );
      const url = `/oficina/visor-bcf?modelo=${encodeURIComponent(
        subido.model_id,
      )}&obra=${encodeURIComponent(proyectoId)}`;
      navegar(url);
    } catch (fallo) {
      const codigo = mensajeError(fallo);
      setMensajeBcf(MENSAJES_BCF[codigo] ?? `No se pudo abrir el 3D (${codigo}).`);
    } finally {
      setSubiendo3d(false);
    }
  };

  const volumenes = () => {
    if (!modelo) {
      return;
    }
    const informe = modelo.informe;
    const parametros = informe.parametros;
    const partidas: PartidaImportada[] = [
      {
        etiqueta: `Muros e=${formatear(parametros.grosor_muro_m, 2)} m h=${formatear(
          parametros.altura_muro_m,
          2,
        )} m · hormigón`,
        cantidad: informe.volumen_muros_m3,
        unidad: "m³",
        ref: `fc:${modelo.id}:muros`,
      },
    ];
    for (const losa of informe.losas_detalle) {
      partidas.push({
        etiqueta: `Forjado ${losa.etiqueta || losa.id} · hormigón`,
        cantidad: losa.volumen_m3,
        unidad: "m³",
        ref: `fc:${modelo.id}:${losa.id}:v`,
      });
      partidas.push({
        etiqueta: `Forjado ${losa.etiqueta || losa.id} · superficie`,
        cantidad: losa.area_m2,
        unidad: "m²",
        ref: `fc:${modelo.id}:${losa.id}:a`,
      });
    }
    onVolumenes(partidas);
    setAviso("Volúmenes añadidos a Mediciones con precio 0.");
  };

  return (
    <section
      data-testid="panel-freecad"
      className="rounded-lg border border-slate-200 bg-white p-4"
    >
      <h2 className="inline-flex items-center gap-2 text-sm font-semibold text-slate-950">
        <Box className="h-4 w-4" />
        Modelo 3D (FreeCAD)
      </h2>
      <p data-testid="freecad-estado" className="mt-1 text-xs text-slate-500">
        {disponible
          ? `FreeCAD listo en el servidor · ${estado?.freecad.motor ?? ""}`
          : "FreeCAD no instalado en el servidor: la generación responderá 501."}
      </p>

      <div className="mt-3 flex flex-wrap items-end gap-2">
        <div>
          <label
            htmlFor="fc-grosor"
            className="block text-xs font-medium text-slate-600"
          >
            Grosor muro (m)
          </label>
          <input
            id="fc-grosor"
            data-testid="freecad-grosor"
            type="number"
            step="0.05"
            min="0.02"
            max="2"
            value={grosor}
            onChange={(evento) => setGrosor(evento.target.value)}
            className="w-24 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
          />
        </div>
        <div>
          <label
            htmlFor="fc-altura"
            className="block text-xs font-medium text-slate-600"
          >
            Altura muro (m)
          </label>
          <input
            id="fc-altura"
            data-testid="freecad-altura"
            type="number"
            step="0.1"
            min="0.1"
            max="30"
            value={altura}
            onChange={(evento) => setAltura(evento.target.value)}
            className="w-24 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
          />
        </div>
        <div>
          <label
            htmlFor="fc-canto"
            className="block text-xs font-medium text-slate-600"
          >
            Canto losa (m)
          </label>
          <input
            id="fc-canto"
            data-testid="freecad-canto"
            type="number"
            step="0.05"
            min="0.02"
            max="2"
            value={canto}
            onChange={(evento) => setCanto(evento.target.value)}
            className="w-24 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
          />
        </div>
        <button
          type="button"
          data-testid="freecad-generar"
          onClick={() => void generar()}
          disabled={generando}
          className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <Hammer className="h-4 w-4" />
          {generando ? "Modelando…" : "Generar modelo"}
        </button>
      </div>

      {error && (
        <p
          role="alert"
          data-testid="freecad-error"
          className="mt-2 text-xs text-red-800"
        >
          {error}
        </p>
      )}
      {aviso && (
        <p role="status" className="mt-2 text-xs text-emerald-800">
          {aviso}
        </p>
      )}

      {modelo && (
        <div data-testid="freecad-informe" className="mt-3 space-y-2 text-xs">
          <p className="text-slate-700">
            {modelo.informe.segmentos} tramos ({formatear(modelo.informe.ml_muros, 3)}{" "}
            ml) · muros {formatear(modelo.informe.volumen_muros_m3, 3)} m³ ·{" "}
            {modelo.informe.losas} losa(s) (
            {formatear(modelo.informe.m2_losas, 2)} m²) ·{" "}
            {modelo.informe.marcadores} marcador(es)
            {modelo.informe.sin_geometria
              ? ` · ${modelo.informe.sin_geometria} sin geometría`
              : ""}
          </p>
          {modelo.informe.losas_detalle.length > 0 && (
            <p className="text-slate-500">
              {modelo.informe.losas_detalle
                .map(
                  (losa) =>
                    `${losa.etiqueta || losa.id} ${formatear(
                      losa.area_m2,
                      2,
                    )} m² / ${formatear(losa.volumen_m3, 3)} m³`,
                )
                .join(" · ")}
            </p>
          )}
          {modelo.informe.avisos.length > 0 && (
            <p className="text-amber-800">{modelo.informe.avisos.join(" · ")}</p>
          )}
          <div className="flex flex-wrap items-center gap-2">
            {["modelo.ifc", "modelo.FCStd", "informe.json"].map((fichero) => (
              <button
                key={fichero}
                type="button"
                data-testid={`freecad-descarga-${fichero}`}
                onClick={() => void descargar(fichero)}
                className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" />
                {fichero}
              </button>
            ))}
            <button
              type="button"
              data-testid="freecad-volumenes"
              onClick={volumenes}
              className="rounded-md border border-slate-300 px-2 py-1.5 font-medium text-slate-700 hover:bg-slate-50"
            >
              Volúmenes → Mediciones
            </button>
            <button
              type="button"
              data-testid="freecad-ver-3d"
              onClick={() => void verEn3D()}
              disabled={subiendo3d}
              className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1.5 font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <View className="h-3.5 w-3.5" />
              {subiendo3d ? "Subiendo…" : "Ver en 3D"}
            </button>
          </div>
          {mensajeBcf && (
            <p
              role="alert"
              data-testid="freecad-3d-mensaje"
              className="text-red-800"
            >
              {mensajeBcf}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
