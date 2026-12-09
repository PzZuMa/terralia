import {
  Activity,
  Building2,
  History,
  LifeBuoy,
  ShieldCheck,
  UserRound,
  Users,
} from "lucide-react";
import { Outlet } from "react-router-dom";

import { ShellLayout, type GrupoShell } from "@/components/ShellLayout";

const GRUPOS: GrupoShell[] = [
  {
    titulo: "Administración",
    enlaces: [
      {
        to: "/plataforma/estudios",
        etiqueta: "Estudios",
        icono: <Building2 className="h-4 w-4" />,
      },
      {
        to: "/plataforma/usuarios",
        etiqueta: "Usuarios",
        icono: <Users className="h-4 w-4" />,
      },
      {
        to: "/plataforma/admins",
        etiqueta: "Admins",
        icono: <ShieldCheck className="h-4 w-4" />,
      },
      {
        to: "/plataforma/asistencia",
        etiqueta: "Asistencia",
        icono: <LifeBuoy className="h-4 w-4" />,
      },
    ],
  },
  {
    titulo: "Observabilidad",
    enlaces: [
      {
        to: "/plataforma/auditoria",
        etiqueta: "Auditoría",
        icono: <History className="h-4 w-4" />,
      },
    ],
  },
  {
    titulo: "Mi cuenta",
    enlaces: [
      {
        to: "/plataforma/perfil",
        etiqueta: "Perfil",
        icono: <UserRound className="h-4 w-4" />,
      },
    ],
  },
];

export function PlatformLayout() {
  return (
    <ShellLayout
      nombre="Terralia"
      subtitulo="Administración de plataforma"
      grupos={GRUPOS}
      registros={false}
      perfilTo="/plataforma/perfil"
      inicio={{
        to: "/plataforma",
        etiqueta: "Plataforma",
        icono: <Activity className="h-4 w-4" />,
        end: true,
      }}
    >
      <Outlet />
    </ShellLayout>
  );
}
