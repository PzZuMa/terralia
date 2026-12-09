import { Navigate, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "@/hooks/useAuth";
import {
  destinoInicial,
  esAdminPlataforma,
  RUTA_INICIO_OFICINA,
} from "@/lib/roles";

export function FullScreenLoader() {
  return (
    <div className="flex min-h-screen items-center justify-center px-6">
      <div className="h-10 w-10 animate-spin rounded-full border-4 border-slate-950 border-t-transparent" />
    </div>
  );
}

export function ProtectedRoute() {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return <FullScreenLoader />;
  }

  return isAuthenticated ? <Outlet /> : <Navigate to="/login" replace />;
}

export function PublicOnlyRoute() {
  const { user, isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return <FullScreenLoader />;
  }

  return isAuthenticated ? (
    <Navigate to={destinoInicial(user)} replace />
  ) : (
    <Outlet />
  );
}

/** Solo usuarios de asiento: el admin de plataforma vuelve a su backoffice. */
export function TenantRoute() {
  const { user, isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return <FullScreenLoader />;
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  if (esAdminPlataforma(user) || !user?.asiento_id) {
    return <Navigate to="/plataforma" replace />;
  }
  return <Outlet />;
}

/** Rutas de gestión del estudio: solo su gestor. */
export function GestorRoute() {
  const { user, isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return <FullScreenLoader />;
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  if (esAdminPlataforma(user)) {
    return <Navigate to="/plataforma" replace />;
  }
  if (!user?.asiento_id) {
    return <Navigate to="/login" replace />;
  }
  if (user.role !== "gestor") {
    return <Navigate to={RUTA_INICIO_OFICINA} replace />;
  }
  return <Outlet />;
}

function SinAccesoPlataforma() {
  const { logout } = useAuth();
  const navigate = useNavigate();

  const salir = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <section className="w-full max-w-md rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-950">
          Acceso restringido
        </h1>
        <p className="mt-3 text-sm leading-6 text-slate-600">
          Esta cuenta no es administradora de plataforma y no tiene un estudio
          asignado. Pide a un administrador que la asigne a un estudio.
        </p>
        <button
          type="button"
          onClick={salir}
          className="mt-5 rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          Salir
        </button>
      </section>
    </div>
  );
}

/**
 * Solo una cuenta de ``platform_admins`` (rol ``platform_admin`` y sin
 * asiento). Un usuario de estudio vuelve a su oficina; una cuenta huérfana ve
 * un aviso claro en vez de entrar en un bucle de redirecciones.
 */
export function PlatformAdminRoute() {
  const { user, isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return <FullScreenLoader />;
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  if (esAdminPlataforma(user)) {
    return <Outlet />;
  }
  if (user?.asiento_id) {
    return <Navigate to={RUTA_INICIO_OFICINA} replace />;
  }
  return <SinAccesoPlataforma />;
}
