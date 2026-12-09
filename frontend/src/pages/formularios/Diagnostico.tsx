import { FORMULARIOS } from "@/data/formularios";
import FormularioPublico from "@/pages/formularios/FormularioPublico";

export default function Diagnostico() {
  return (
    <FormularioPublico
      tipo="diagnostico"
      definicion={FORMULARIOS.diagnostico}
    />
  );
}
