import { useState, type FormEvent } from "react";

import { mensajeErrorPlataforma } from "@/api/errores";
import { actualizarUsuario, resetearPassword } from "@/api/plataforma";
import { Modal } from "@/components/Modal";
import { etiquetaRol } from "@/lib/roles";
import type { UsuarioPlataforma } from "@/types/plataforma";

interface Props {
  usuario: UsuarioPlataforma;
  onChanged: () => Promise<void> | void;
  onClose: () => void;
}

export function GestionAsistencia({ usuario, onChanged, onClose }: Props) {
  const [password, setPassword] = useState("");
  const [activo, setActivo] = useState(usuario.is_active);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [copiado, setCopiado] = useState(false);

  const ejecutar = async (accion: () => Promise<unknown>, exito: string) => {
    setError(null);
    setMensaje(null);
    setOcupado(true);
    try {
      await accion();
      await onChanged();
      setMensaje(exito);
      return true;
    } catch (err) {
      setError(mensajeErrorPlataforma(err));
      return false;
    } finally {
      setOcupado(false);
    }
  };

  const guardarPassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await ejecutar(async () => {
      await resetearPassword(usuario.id, password);
      setPassword("");
    }, "Contraseña restablecida.");
  };

  const cambiarEstado = async () => {
    const accion = activo ? "desactivar" : "reactivar";
    const confirmado = window.confirm(
      `¿Quieres ${accion} la cuenta de ${usuario.email}?`,
    );
    if (!confirmado) {
      return;
    }
    const ok = await ejecutar(
      () => actualizarUsuario(usuario.id, { is_active: !activo }),
      activo
        ? "Cuenta desactivada. Ya no podrá iniciar sesión."
        : "Cuenta reactivada.",
    );
    if (ok) {
      setActivo(!activo);
    }
  };

  const copiarCodigo = async () => {
    if (!usuario.codigo) {
      return;
    }
    try {
      await navigator.clipboard.writeText(usuario.codigo);
      setCopiado(true);
      window.setTimeout(() => setCopiado(false), 2000);
    } catch {
      setError("No se pudo copiar el código. Selecciónalo manualmente.");
    }
  };

  return (
    <Modal
      titulo={`Asistencia: ${usuario.email}`}
      descripcion="Ayuda con el acceso sin cambiar el rol ni el estudio del usuario."
      onClose={onClose}
      tamano="lg"
    >
      <div data-testid="gestion-asistencia">
        {mensaje ? (
          <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
            {mensaje}
          </p>
        ) : null}
        {error ? (
          <p className="mt-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            {error}
          </p>
        ) : null}

        <dl className="mt-3 grid gap-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-3 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-xs font-medium text-slate-500">Nombre</dt>
            <dd className="text-slate-900">{usuario.full_name}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">Estudio</dt>
            <dd className="text-slate-900">{usuario.asiento_codigo}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">Rol</dt>
            <dd className="text-slate-900">{etiquetaRol(usuario.role)}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">Estado</dt>
            <dd className="text-slate-900">
              {activo ? "Activo" : "Inactivo"}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">
              Último acceso
            </dt>
            <dd className="text-slate-900">
              {usuario.last_login
                ? new Date(usuario.last_login).toLocaleString("es-ES")
                : "Nunca"}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">
              Código de acceso
            </dt>
            <dd className="flex items-center gap-2">
              <code className="select-all font-mono text-xs text-slate-900">
                {usuario.codigo ?? "Sin código"}
              </code>
              {usuario.codigo ? (
                <button
                  type="button"
                  onClick={copiarCodigo}
                  className="text-xs font-medium text-slate-700 underline-offset-2 hover:underline"
                >
                  {copiado ? "Copiado" : "Copiar"}
                </button>
              ) : null}
            </dd>
          </div>
        </dl>

        <div className="mt-5 grid gap-5 lg:grid-cols-2">
          <form onSubmit={guardarPassword} className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-800">
              Restablecer contraseña
            </h3>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">
                Nueva contraseña (mínimo 12 caracteres)
              </span>
              <input
                type="password"
                minLength={12}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </label>
            <button
              type="submit"
              disabled={ocupado}
              className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              Restablecer contraseña
            </button>
            <p className="text-xs text-slate-500">
              El cambio no invalida los tokens ya emitidos. Para cortar el
              acceso, desactiva la cuenta.
            </p>
          </form>

          <div>
            <h3 className="text-sm font-semibold text-slate-800">
              Acceso a la cuenta
            </h3>
            <p className="mt-1 text-xs text-slate-500">
              {activo
                ? "La cuenta puede iniciar sesión."
                : "La cuenta está bloqueada para iniciar sesión."}
            </p>
            <button
              type="button"
              onClick={cambiarEstado}
              disabled={ocupado}
              className={
                activo
                  ? "mt-2 rounded-md border border-red-200 px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-60"
                  : "mt-2 rounded-md border border-emerald-200 px-3 py-2 text-sm font-medium text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
              }
            >
              {activo ? "Desactivar cuenta" : "Reactivar cuenta"}
            </button>
          </div>
        </div>

        <div className="mt-5 flex justify-end border-t border-slate-200 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Cerrar
          </button>
        </div>
      </div>
    </Modal>
  );
}
