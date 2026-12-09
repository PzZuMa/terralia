import {
  actualizarApunte,
  borrarApunte,
  crearApunte,
  listarApuntes,
} from "@/api/oficina";
import type { Apunte, EntradaApunte } from "@/types/oficina";

import { useExpedientes } from "./useExpedientes";
import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
} from "./VistaOficina";

const TIPOS = ["ingreso", "gasto"];
const CATEGORIAS = [
  "honorarios",
  "colaboradores",
  "subcontratas",
  "seguros/colegiación",
  "oficina/alquiler",
  "software/suscripciones",
  "desplazamientos",
  "tributos",
  "otros",
];

function euros(importe: number): string {
  return `${importe.toFixed(2)} €`;
}

/**
 * Apuntes económicos.
 *
 * En el legacy era una sección CRUD dentro de la vista Economía, no una vista
 * de primer nivel. Aquí se convierte en vista propia (adaptación documentada);
 * los agregados de Economía (ingresos/gastos del año, rentabilidad) son de
 * EX-13 y no se implementan.
 */
export default function Apuntes() {
  const { opciones, etiqueta } = useExpedientes();

  const campos: CampoFormulario[] = [
    { k: "fecha", etiqueta: "Fecha", tipo: "date", obligatorio: true },
    {
      k: "tipo",
      etiqueta: "Tipo",
      tipo: "select",
      obligatorio: true,
      opciones: TIPOS.map((tipo) => ({ valor: tipo, etiqueta: tipo })),
    },
    {
      k: "categoria",
      etiqueta: "Categoría",
      tipo: "select",
      opciones: CATEGORIAS.map((categoria) => ({
        valor: categoria,
        etiqueta: categoria,
      })),
    },
    { k: "concepto", etiqueta: "Concepto", obligatorio: true },
    {
      k: "importe",
      etiqueta: "Importe (€)",
      tipo: "number",
      obligatorio: true,
      paso: "0.01",
      placeholder: "0.00",
    },
    {
      k: "expedienteId",
      etiqueta: "Expediente (imputación)",
      tipo: "select",
      opciones,
    },
  ];

  const columnas: Array<Columna<Apunte>> = [
    { clave: "fecha", etiqueta: "Fecha" },
    { clave: "tipo", etiqueta: "Tipo" },
    { clave: "categoria", etiqueta: "Categoría" },
    { clave: "concepto", etiqueta: "Concepto" },
    { clave: "importe", etiqueta: "Importe", render: (apunte) => euros(apunte.importe) },
    {
      clave: "expedienteId",
      etiqueta: "Expediente",
      render: (apunte) => etiqueta(apunte.expedienteId),
    },
  ];

  return (
    <VistaOficina<Apunte>
      titulo="Apuntes"
      descripcion="Ingresos y gastos del estudio con imputación opcional a expediente. Los agregados económicos son de EX-13."
      clave="apuntes"
      etiquetaNuevo="Nuevo apunte"
      listar={listarApuntes}
      crear={(item) => crearApunte(item as unknown as EntradaApunte)}
      actualizar={(id, item) =>
        actualizarApunte(id, item as unknown as Partial<EntradaApunte>)
      }
      borrar={borrarApunte}
      campos={campos}
      columnas={columnas}
      aValores={(apunte) => ({
        fecha: apunte.fecha,
        tipo: apunte.tipo,
        categoria: apunte.categoria ?? "",
        concepto: apunte.concepto,
        importe: String(apunte.importe),
        expedienteId: apunte.expedienteId ?? "",
      })}
      etiquetaBorrado={(apunte) => `${apunte.fecha} · ${apunte.concepto}`}
    />
  );
}
