import { Outlet } from "react-router-dom";
import {
  BadgeEuro,
  BookOpen,
  Building2,
  Briefcase,
  Calculator,
  ClipboardCheck,
  ClipboardList,
  Clock,
  Eye,
  FileSearch,
  FileText,
  FolderOpen,
  LayoutDashboard,
  Lightbulb,
  ListChecks,
  MessageSquare,
  Microscope,
  Network,
  PencilRuler,
  Scale,
  ScrollText,
  Sparkles,
  UserRound,
  Users,
  Wallet,
} from "lucide-react";

import { ShellLayout, type GrupoShell } from "@/components/ShellLayout";
import {
  ROLES_ECONOMIA,
  ROLES_ESTUDIO_TITULAR,
  ROLES_GESTION_USUARIOS,
  ROLES_SIN_DELINEANTE,
  RUTA_INICIO_OFICINA,
} from "@/lib/roles";

const GRUPOS: GrupoShell[] = [
  {
    titulo: "Captar trabajo",
    enlaces: [
      {
        to: "/oficina/clientes",
        etiqueta: "Clientes",
        icono: <Users className="h-4 w-4" />,
      },
      {
        to: "/oficina/encargos",
        etiqueta: "Encargos",
        icono: <Briefcase className="h-4 w-4" />,
      },
      {
        to: "/oficina/peritaciones",
        etiqueta: "Peritaciones",
        icono: <Microscope className="h-4 w-4" />,
      },
    ],
  },
  {
    titulo: "Obra y expedientes",
    enlaces: [
      {
        to: "/oficina/expedientes",
        etiqueta: "Expedientes",
        icono: <FolderOpen className="h-4 w-4" />,
      },
      {
        to: "/oficina/ordenes",
        etiqueta: "Órdenes",
        icono: <ClipboardList className="h-4 w-4" />,
      },
      {
        to: "/oficina/certificaciones",
        etiqueta: "Certificaciones",
        icono: <BadgeEuro className="h-4 w-4" />,
        soloRoles: ROLES_SIN_DELINEANTE,
      },
      {
        to: "/oficina/actas",
        etiqueta: "Actas",
        icono: <FileText className="h-4 w-4" />,
      },
      {
        to: "/oficina/licencias",
        etiqueta: "Licencias",
        icono: <ScrollText className="h-4 w-4" />,
      },
      {
        to: "/oficina/tareas",
        etiqueta: "Tareas",
        icono: <ListChecks className="h-4 w-4" />,
      },
      {
        to: "/oficina/acta-evaluacion",
        etiqueta: "Acta eval.",
        icono: <ClipboardCheck className="h-4 w-4" />,
      },
    ],
  },
  {
    titulo: "Economía",
    enlaces: [
      {
        to: "/oficina/economia",
        etiqueta: "Economía",
        icono: <Calculator className="h-4 w-4" />,
        soloRoles: ROLES_ECONOMIA,
      },
      {
        to: "/oficina/apuntes",
        etiqueta: "Apuntes",
        icono: <Wallet className="h-4 w-4" />,
        soloRoles: ROLES_ECONOMIA,
      },
    ],
  },
  {
    titulo: "Tiempo",
    enlaces: [
      {
        to: "/oficina/horas",
        etiqueta: "Horas",
        icono: <Clock className="h-4 w-4" />,
      },
      {
        to: "/oficina/diario",
        etiqueta: "Diario",
        icono: <BookOpen className="h-4 w-4" />,
      },
    ],
  },
  {
    titulo: "Equipo IA",
    enlaces: [
      {
        to: "/oficina/organizacion",
        etiqueta: "Organización",
        icono: <Network className="h-4 w-4" />,
      },
      {
        to: "/oficina/copiloto",
        etiqueta: "Copiloto",
        icono: <Sparkles className="h-4 w-4" />,
      },
    ],
  },
  {
    titulo: "Normativa e IA",
    enlaces: [
      {
        to: "/oficina/normativa",
        etiqueta: "Normativa",
        icono: <Scale className="h-4 w-4" />,
      },
      {
        to: "/oficina/asistente",
        etiqueta: "Asistente",
        icono: <MessageSquare className="h-4 w-4" />,
      },
    ],
  },
  {
    titulo: "Aprender",
    enlaces: [
      {
        to: "/oficina/lecciones",
        etiqueta: "Lecciones",
        icono: <Lightbulb className="h-4 w-4" />,
      },
    ],
  },
  {
    titulo: "Mi estudio",
    enlaces: [
      {
        to: "/oficina/estudio",
        etiqueta: "Estudio",
        icono: <Building2 className="h-4 w-4" />,
        soloRoles: ROLES_ESTUDIO_TITULAR,
      },
      {
        to: "/oficina/datos-estudio",
        etiqueta: "Datos estudio",
        icono: <FileSearch className="h-4 w-4" />,
        soloRoles: ROLES_ESTUDIO_TITULAR,
      },
      {
        to: "/oficina/vigilancia",
        etiqueta: "Vigilancia",
        icono: <Eye className="h-4 w-4" />,
        soloRoles: ROLES_ESTUDIO_TITULAR,
      },
      {
        to: "/oficina/usuarios",
        etiqueta: "Usuarios",
        icono: <Users className="h-4 w-4" />,
        soloRoles: ROLES_GESTION_USUARIOS,
      },
    ],
  },
  {
    titulo: "Mi cuenta",
    enlaces: [
      {
        to: "/oficina/perfil",
        etiqueta: "Perfil",
        icono: <UserRound className="h-4 w-4" />,
      },
    ],
  },
];

export function Layout() {
  return (
    <ShellLayout
      nombre="Terralia"
      subtitulo="Oficina técnica"
      grupos={GRUPOS}
      perfilTo="/oficina/perfil"
      inicio={{
        to: RUTA_INICIO_OFICINA,
        etiqueta: "Inicio",
        icono: <LayoutDashboard className="h-4 w-4" />,
        end: true,
      }}
      destacado={{
        to: "/oficina/mesa",
        etiqueta: "Mesa",
        icono: <PencilRuler className="h-4 w-4" />,
      }}
    >
      <Outlet />
    </ShellLayout>
  );
}
