import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Upload } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { mensajeError } from "@/api/errores";
import { exportarPaquete, importarPaquete } from "@/api/ex14";
import { listarProyectos } from "@/api/mesa";
import {
  actualizarExpediente,
  borrarExpediente,
  crearExpediente,
  listarClientes,
  listarExpedientes,
} from "@/api/oficina";
import { listarEvidencias } from "@/api/urbalex";
import { CeldaTexto } from "@/components/CeldaTexto";
import { descargarBlob } from "@/lib/descargas";
import {
  datosVisibles,
  ultimasConsultasPorExpediente,
} from "@/lib/urbalexEnlace";
import type { EntradaExpediente, Expediente } from "@/types/oficina";

import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
  type Opcion,
} from "./VistaOficina";

const TIPOS = [
  "obra nueva",
  "reforma",
  "ampliación",
  "informe/peritación",
  "licencias",
  "otro",
];

const ESTADOS = ["en tramitación", "en obra", "terminado", "archivado"];

function opciones(valores: string[]): Opcion[] {
  return valores.map((valor) => ({ valor, etiqueta: valor }));
}

function nombreSeguro(texto: string): string {
  return texto.replace(/[^\w-]+/g, "") || "expediente";
}

export default function Expedientes() {
  const queryClient = useQueryClient();
  const [mensajePaquete, setMensajePaquete] = useState<string | null>(null);
  const [errorPaquete, setErrorPaquete] = useState<string | null>(null);

  const clientes = useQuery({
    queryKey: ["oficina", "clientes"],
    queryFn: listarClientes,
  });
  const proyectos = useQuery({
    queryKey: ["mesa", "proyectos"],
    queryFn: listarProyectos,
  });
  const evidencias = useQuery({
    queryKey: ["urbalex", "evidencias", "ficha"],
    queryFn: () => listarEvidencias(),
    retry: false,
  });
  const consultasCitadas = useMemo(
    () =>
      ultimasConsultasPorExpediente(evidencias.data?.evidencias ?? []),
    [evidencias.data],
  );

  const listaClientes = clientes.data ?? [];
  const opcionesCliente: Opcion[] = listaClientes.map((cliente) => ({
    valor: cliente.id,
    etiqueta: cliente.nombre,
  }));
  const nombreCliente = new Map(
    listaClientes.map((cliente) => [cliente.id, cliente.nombre]),
  );

  const listaProyectos = proyectos.data ?? [];
  const opcionesObra: Opcion[] = listaProyectos.map((proyecto) => ({
    valor: proyecto.id,
    etiqueta: proyecto.nombre,
  }));
  const nombreObra = new Map(
    listaProyectos.map((proyecto) => [proyecto.id, proyecto.nombre]),
  );

  const campos: CampoFormulario[] = [
    { k: "ref", etiqueta: "Referencia", obligatorio: true, placeholder: "2026-014" },
    { k: "titulo", etiqueta: "Título", obligatorio: true },
    {
      k: "clienteId",
      etiqueta: "Cliente",
      tipo: "select",
      opciones: opcionesCliente,
    },
    {
      k: "obraId",
      etiqueta: "Obra (mesa de medición)",
      tipo: "select",
      opciones: opcionesObra,
    },
    { k: "direccion", etiqueta: "Dirección de la obra", tipo: "textarea" },
    { k: "municipio", etiqueta: "Municipio" },
    { k: "tipo", etiqueta: "Tipo", tipo: "select", opciones: opciones(TIPOS) },
    { k: "estado", etiqueta: "Estado", tipo: "select", opciones: opciones(ESTADOS) },
    {
      k: "honorarios",
      etiqueta: "Honorarios pactados (€)",
      tipo: "number",
      paso: "0.01",
    },
    {
      k: "horasPrevistas",
      etiqueta: "Horas previstas",
      tipo: "number",
      paso: "0.01",
    },
    { k: "notas", etiqueta: "Notas", tipo: "textarea" },
  ];

  const columnas: Array<Columna<Expediente>> = [
    { clave: "ref", etiqueta: "Referencia" },
    { clave: "titulo", etiqueta: "Título" },
    {
      clave: "clienteId",
      etiqueta: "Cliente",
      render: (expediente) =>
        expediente.clienteId
          ? (nombreCliente.get(expediente.clienteId) ?? "—")
          : "—",
    },
    {
      clave: "obraId",
      etiqueta: "Obra",
      render: (expediente) =>
        expediente.obraId
          ? (nombreObra.get(expediente.obraId) ?? "—")
          : "—",
    },
    { clave: "municipio", etiqueta: "Municipio" },
    { clave: "estado", etiqueta: "Estado" },
    {
      clave: "direccion",
      etiqueta: "Dirección",
      render: (expediente) => <CeldaTexto valor={expediente.direccion} />,
    },
    { clave: "tipo", etiqueta: "Tipo" },
    {
      clave: "horasPrevistas",
      etiqueta: "Horas prev.",
      render: (expediente) =>
        expediente.horasPrevistas === null
          ? "—"
          : `${expediente.horasPrevistas} h`,
    },
    {
      clave: "notas",
      etiqueta: "Notas",
      render: (expediente) => <CeldaTexto valor={expediente.notas} />,
    },
    {
      clave: "honorarios",
      etiqueta: "Honorarios",
      render: (expediente) =>
        expediente.honorarios === null
          ? "—"
          : new Intl.NumberFormat("es-ES", {
              style: "currency",
              currency: "EUR",
            }).format(expediente.honorarios),
    },
  ];

  const descargar = async (expediente: Expediente) => {
    setErrorPaquete(null);
    setMensajePaquete(null);
    try {
      const paquete = await exportarPaquete(expediente.id);
      descargarBlob(
        new Blob([JSON.stringify(paquete, null, 2)], {
          type: "application/json",
        }),
        `paquete-${nombreSeguro(expediente.ref)}.json`,
      );
      setMensajePaquete(
        `Paquete exportado: ${paquete.manifiesto.conteos.evidencias} evidencias · ` +
          `${paquete.manifiesto.conteos.topics} incidencias BCF.`,
      );
    } catch (fallo) {
      setErrorPaquete(mensajeError(fallo));
    }
  };

  const importar = async (fichero: File) => {
    setErrorPaquete(null);
    setMensajePaquete(null);
    try {
      const paquete = JSON.parse(await fichero.text());
      const resultado = await importarPaquete(paquete);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["oficina", "expedientes"] }),
        queryClient.invalidateQueries({ queryKey: ["mesa", "proyectos"] }),
      ]);
      setMensajePaquete(
        `Importado: expediente ${resultado.importado.expediente ? "sí" : "no"}, ` +
          `proyecto ${resultado.importado.proyectoId ? "nuevo" : "no"}. ` +
          `Omitidos: expediente ${resultado.omitidos.expediente ? "sí" : "no"}, ` +
          `evidencias ${resultado.omitidos.evidencias}, ` +
          `topics ${resultado.omitidos.topics}.`,
      );
    } catch (fallo) {
      setErrorPaquete(
        fallo instanceof SyntaxError
          ? "El fichero no es un paquete JSON válido."
          : mensajeError(fallo),
      );
    }
  };

  return (
    <VistaOficina<Expediente>
      titulo="Expedientes"
      descripcion="Expedientes del asiento, con su cliente, obra, estado y honorarios pactados."
      clave="expedientes"
      etiquetaNuevo="Nuevo expediente"
      listar={listarExpedientes}
      crear={(item) => crearExpediente(item as unknown as EntradaExpediente)}
      actualizar={(id, item) =>
        actualizarExpediente(id, item as unknown as Partial<EntradaExpediente>)
      }
      borrar={borrarExpediente}
      campos={campos}
      columnas={columnas}
      aValores={(expediente) => ({
        ref: expediente.ref,
        titulo: expediente.titulo,
        clienteId: expediente.clienteId ?? "",
        obraId: expediente.obraId ?? "",
        direccion: expediente.direccion ?? "",
        municipio: expediente.municipio ?? "",
        tipo: expediente.tipo ?? "",
        estado: expediente.estado ?? "",
        honorarios:
          expediente.honorarios === null ? "" : String(expediente.honorarios),
        horasPrevistas:
          expediente.horasPrevistas === null
            ? ""
            : String(expediente.horasPrevistas),
        notas: expediente.notas ?? "",
      })}
      etiquetaBorrado={(expediente) =>
        `${expediente.ref} · ${expediente.titulo}`
      }
      accionesExtra={(expediente) => {
        const ultima = consultasCitadas.get(expediente.id);
        const datosConsulta = datosVisibles(ultima);
        const fecha = datosConsulta?.creadoEn
          ? new Date(datosConsulta.creadoEn)
          : null;
        return (
          <div className="flex flex-wrap items-center justify-end gap-2">
            {ultima && datosConsulta ? (
              <Link
                to={`/oficina/normativa?expedienteId=${encodeURIComponent(expediente.id)}`}
                data-testid={`ultima-consulta-${expediente.id}`}
                title="Abre Normativa con este expediente activo; la consulta está en Evidencias"
                className="max-w-48 text-right text-xs text-sky-700 underline"
              >
                ⚖ Última consulta citada (
                {fecha && !Number.isNaN(fecha.getTime())
                  ? fecha.toLocaleDateString("es-ES")
                  : "sin fecha"}
                ): {datosConsulta.pregunta.slice(0, 90)}
              </Link>
            ) : null}
            <button
              type="button"
              aria-label="Paquete"
              title="Exportar el expediente completo como JSON obra-paquete/1"
              onClick={() => void descargar(expediente)}
              className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
            >
              <Download className="h-4 w-4" />
            </button>
          </div>
        );
      }}
    >
      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            <Upload className="h-4 w-4" />
            Importar paquete
            <input
              data-testid="input-paquete"
              type="file"
              accept=".json,application/json"
              className="hidden"
              onChange={(evento) => {
                const fichero = evento.target.files?.[0];
                if (fichero) {
                  void importar(fichero);
                }
                evento.target.value = "";
              }}
            />
          </label>
          <p className="text-xs text-slate-500">
            JSON abierto <code>obra-paquete/1</code>: mesa, evidencias del
            expediente e incidencias BCF si hay sidecar.
          </p>
        </div>
        {mensajePaquete ? (
          <p
            data-testid="mensaje-paquete"
            role="status"
            className="mt-3 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-900"
          >
            {mensajePaquete}
          </p>
        ) : null}
        {errorPaquete ? (
          <p
            role="alert"
            className="mt-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700"
          >
            {errorPaquete}
          </p>
        ) : null}
      </section>
    </VistaOficina>
  );
}
