import type { ReactNode } from "react";

/** Celda de texto largo: una línea, con el contenido completo en el título. */
export function CeldaTexto({
  valor,
  vacio = "—",
}: {
  valor: ReactNode;
  vacio?: string;
}) {
  if (valor === null || valor === undefined || valor === "") {
    return <span className="text-tinta-3">{vacio}</span>;
  }
  return (
    <span
      title={typeof valor === "string" ? valor : undefined}
      className="block max-w-[260px] truncate"
    >
      {valor}
    </span>
  );
}
