import {
  actualizarCliente,
  borrarCliente,
  crearCliente,
  listarClientes,
} from "@/api/oficina";
import type { Cliente, EntradaCliente } from "@/types/oficina";
import { CeldaTexto } from "@/components/CeldaTexto";

import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
} from "./VistaOficina";

const CAMPOS: CampoFormulario[] = [
  { k: "nombre", etiqueta: "Nombre / razón social", obligatorio: true },
  { k: "nif", etiqueta: "NIF / CIF" },
  { k: "contacto", etiqueta: "Persona de contacto" },
  { k: "telefono", etiqueta: "Teléfono" },
  { k: "email", etiqueta: "Email", tipo: "email" },
  { k: "direccion", etiqueta: "Dirección", tipo: "textarea" },
  { k: "notas", etiqueta: "Notas", tipo: "textarea" },
];

const COLUMNAS: Array<Columna<Cliente>> = [
  { clave: "nombre", etiqueta: "Nombre" },
  { clave: "nif", etiqueta: "NIF" },
  { clave: "contacto", etiqueta: "Contacto" },
  { clave: "telefono", etiqueta: "Teléfono" },
  { clave: "email", etiqueta: "Email" },
  {
    clave: "direccion",
    etiqueta: "Dirección",
    render: (cliente) => <CeldaTexto valor={cliente.direccion} />,
  },
  {
    clave: "notas",
    etiqueta: "Notas",
    render: (cliente) => <CeldaTexto valor={cliente.notas} />,
  },
];

function aValores(cliente: Cliente): Record<string, string> {
  return {
    nombre: cliente.nombre,
    nif: cliente.nif ?? "",
    contacto: cliente.contacto ?? "",
    telefono: cliente.telefono ?? "",
    email: cliente.email ?? "",
    direccion: cliente.direccion ?? "",
    notas: cliente.notas ?? "",
  };
}

export default function Clientes() {
  return (
    <VistaOficina<Cliente>
      titulo="Clientes"
      descripcion="Cartera de clientes del asiento: datos de contacto y notas de relación."
      clave="clientes"
      etiquetaNuevo="Nuevo cliente"
      listar={listarClientes}
      crear={(item) => crearCliente(item as unknown as EntradaCliente)}
      actualizar={(id, item) =>
        actualizarCliente(id, item as unknown as Partial<EntradaCliente>)
      }
      borrar={borrarCliente}
      campos={CAMPOS}
      columnas={COLUMNAS}
      aValores={aValores}
      etiquetaBorrado={(cliente) => cliente.nombre}
    />
  );
}
