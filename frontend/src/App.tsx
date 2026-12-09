import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";

import { Layout } from "@/components/Layout";
import { PlatformLayout } from "@/components/PlatformLayout";
import {
  PlatformAdminRoute,
  PublicOnlyRoute,
  GestorRoute,
  TenantRoute,
} from "@/components/RouteGuards";
import Asistente from "@/pages/Asistente";
import Copiloto from "@/pages/Copiloto";
import Dashboard from "@/pages/Dashboard";
import Login from "@/pages/Login";
import Normativa from "@/pages/Normativa";
import Organizacion from "@/pages/Organizacion";
import Perfil from "@/pages/Perfil";
import Diagnostico from "@/pages/formularios/Diagnostico";
import Formulario2 from "@/pages/formularios/Formulario2";
import Mesa from "@/pages/mesa/Mesa";
import VisorBcf from "@/pages/mesa/VisorBcf";
import ActaEvaluacion from "@/pages/oficina/ActaEvaluacion";
import Actas from "@/pages/oficina/Actas";
import Apuntes from "@/pages/oficina/Apuntes";
import Certificaciones from "@/pages/oficina/Certificaciones";
import Clientes from "@/pages/oficina/Clientes";
import DatosEstudio from "@/pages/oficina/DatosEstudio";
import Diario from "@/pages/oficina/Diario";
import Economia from "@/pages/oficina/Economia";
import Encargos from "@/pages/oficina/Encargos";
import Estudio from "@/pages/oficina/Estudio";
import Expedientes from "@/pages/oficina/Expedientes";
import Horas from "@/pages/oficina/Horas";
import Lecciones from "@/pages/oficina/Lecciones";
import Licencias from "@/pages/oficina/Licencias";
import Ordenes from "@/pages/oficina/Ordenes";
import Peritaciones from "@/pages/oficina/Peritaciones";
import Tareas from "@/pages/oficina/Tareas";
import UsuariosEstudio from "@/pages/oficina/UsuariosEstudio";
import Vigilancia from "@/pages/oficina/Vigilancia";
import Admins from "@/pages/plataforma/Admins";
import Asistencia from "@/pages/plataforma/Asistencia";
import Auditoria from "@/pages/plataforma/Auditoria";
import EstudioDetalle from "@/pages/plataforma/EstudioDetalle";
import Estudios from "@/pages/plataforma/Estudios";
import PlatformDashboard from "@/pages/plataforma/PlatformDashboard";
import Usuarios from "@/pages/plataforma/Usuarios";

/** Conserva query y hash al redirigir enlaces antiguos a su ruta de oficina. */
function RedireccionOficina({ destino }: { destino: string }) {
  const { search, hash } = useLocation();
  return <Navigate to={`${destino}${search}${hash}`} replace />;
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        {/* Portada pública: la raíz es la landing y el login, no la oficina.
            Un usuario con sesión vuelve a su árbol (/oficina o /plataforma). */}
        <Route element={<PublicOnlyRoute />}>
          <Route path="/" element={<Login />} />
          <Route path="/login" element={<Login />} />
        </Route>

        {/* Formularios públicos: fuera de los guards de sesión.
            No redirigen a /login ni expulsan a un usuario de plataforma. */}
        <Route path="/diagnostico" element={<Diagnostico />} />
        <Route path="/formulario2" element={<Formulario2 />} />

        {/* Árbol de plataforma: solo cuentas de platform_admins. */}
        <Route element={<PlatformAdminRoute />}>
          <Route element={<PlatformLayout />}>
            <Route path="/plataforma" element={<PlatformDashboard />} />
            <Route path="/plataforma/estudios" element={<Estudios />} />
            <Route
              path="/plataforma/estudios/:id"
              element={<EstudioDetalle />}
            />
            <Route path="/plataforma/usuarios" element={<Usuarios />} />
            <Route path="/plataforma/admins" element={<Admins />} />
            <Route path="/plataforma/asistencia" element={<Asistencia />} />
            <Route path="/plataforma/auditoria" element={<Auditoria />} />
            <Route path="/plataforma/perfil" element={<Perfil />} />
          </Route>
        </Route>

        {/* Árbol de oficina: todo cuelga de /oficina. Exige asiento; el admin
            de plataforma vuelve a /plataforma. */}
        <Route element={<TenantRoute />}>
          <Route path="/oficina/visor-bcf" element={<VisorBcf />} />
          {/* Mesa vive fuera del shell: es un espacio de trabajo a pantalla
              completa y solo conserva el botón de volver a la oficina. */}
          <Route path="/oficina/mesa" element={<Mesa />} />
          <Route element={<Layout />}>
            <Route path="/oficina" element={<Dashboard />} />
            <Route path="/oficina/clientes" element={<Clientes />} />
            <Route path="/oficina/expedientes" element={<Expedientes />} />
            <Route path="/oficina/encargos" element={<Encargos />} />
            <Route path="/oficina/ordenes" element={<Ordenes />} />
            <Route
              path="/oficina/certificaciones"
              element={<Certificaciones />}
            />
            <Route path="/oficina/economia" element={<Economia />} />
            <Route path="/oficina/actas" element={<Actas />} />
            <Route path="/oficina/licencias" element={<Licencias />} />
            <Route path="/oficina/tareas" element={<Tareas />} />
            <Route path="/oficina/lecciones" element={<Lecciones />} />
            <Route path="/oficina/peritaciones" element={<Peritaciones />} />
            <Route path="/oficina/apuntes" element={<Apuntes />} />
            <Route path="/oficina/horas" element={<Horas />} />
            <Route path="/oficina/diario" element={<Diario />} />
            <Route
              path="/oficina/acta-evaluacion"
              element={<ActaEvaluacion />}
            />
            <Route path="/oficina/estudio" element={<Estudio />} />
            <Route path="/oficina/datos-estudio" element={<DatosEstudio />} />
            <Route path="/oficina/vigilancia" element={<Vigilancia />} />
            <Route path="/oficina/perfil" element={<Perfil />} />
            <Route element={<GestorRoute />}>
              <Route path="/oficina/usuarios" element={<UsuariosEstudio />} />
            </Route>
            <Route path="/oficina/asistente" element={<Asistente />} />
            <Route path="/oficina/copiloto" element={<Copiloto />} />
            <Route path="/oficina/normativa" element={<Normativa />} />
            <Route path="/oficina/organizacion" element={<Organizacion />} />
          </Route>
        </Route>

        {/* Enlaces antiguos: conservan query y hash y acaban en el árbol de
            oficina. No son rutas canónicas; la navegación usa /oficina/*. */}
        <Route
          path="/oficina/trazas"
          element={<RedireccionOficina destino="/oficina" />}
        />
        <Route
          path="/mesa"
          element={<RedireccionOficina destino="/oficina/mesa" />}
        />
        <Route
          path="/asistente"
          element={<RedireccionOficina destino="/oficina/asistente" />}
        />
        <Route
          path="/copiloto"
          element={<RedireccionOficina destino="/oficina/copiloto" />}
        />
        <Route
          path="/normativa"
          element={<RedireccionOficina destino="/oficina/normativa" />}
        />
        <Route
          path="/organizacion"
          element={<RedireccionOficina destino="/oficina/organizacion" />}
        />
        <Route
          path="/visor-bcf"
          element={<RedireccionOficina destino="/oficina/visor-bcf" />}
        />

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
