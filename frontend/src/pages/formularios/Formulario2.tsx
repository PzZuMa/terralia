import { FORMULARIOS } from "@/data/formularios";
import FormularioPublico from "@/pages/formularios/FormularioPublico";

export default function Formulario2() {
  return (
    <FormularioPublico
      tipo="formulario2"
      definicion={FORMULARIOS.formulario2}
    />
  );
}
