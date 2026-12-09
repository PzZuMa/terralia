import { useState, type FormEvent } from "react";

import {
  actualizarAdmin,
  borrarAdminDefinitivo,
  desactivarAdmin,
  resetearPasswordAdmin,
} from "@/api/admins";
import { mensajeErrorPlataforma } from "@/api/errores";
import { Modal } from "@/components/Modal";
import type { AdminPlataforma } from "@/types/plataforma";

interface Props {
  admin: AdminPlataforma;
  onChanged: () => Promise<void> | void;
  onClose: () => void;
}

export function GestionAdmin({ admin, onChanged, onClose }: Props) {
  const [fullName, setFullName] = useState(admin.full_name);
  const [activo, setActivo] = useState(admin.is_active);
  const [password, setPassword] = useState("");
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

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

  const guardar = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await ejecutar(
      () => actualizarAdmin(admin.id, { full_name: fullName, is_active: activo }),
      "Administrador actualizado.",
    );
  };

  const guardarPassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await ejecutar(async () => {
      await resetearPasswordAdmin(admin.id, password);
      setPassword("");
    }, "Contraseña restablecida.");
  };

  const baja = async () => {
    const confirmado = window.confirm(
      `¿Desactivar a ${admin.email}? La cuenta dejará de poder entrar en el backoffice.`,
    );
    if (!confirmado) {
      return;
    }
    const ok = await ejecutar(
      () => desactivarAdmin(admin.id),
      "Administrador desactivado.",
    );
    if (ok) {
      setActivo(false);
    }
  };

  const borrar = async () => {
    const confirmado = window.confirm(
      `¿Borrar definitivamente a ${admin.email}? Se elimina la cuenta y no se puede deshacer.`,
    );
    if (!confirmado) {
      return;
    }
    const borrado = await ejecutar(
      () => borrarAdminDefinitivo(admin.id),
      "Administrador borrado definitivamente.",
    );
    if (borrado) {
      onClose();
    }
  };

  return (
    <Modal
      titulo={`Gestionar ${admin.email}`}
      descripcion="Cuenta de administración de plataforma (sin estudio)."
      onClose={onClose}
      tamano="lg"
    >
      <div data-testid="gestion-admin">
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

        <div className="mt-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-2">
          <p className="text-xs font-medium text-slate-500">Código de acceso</p>
          <code className="mt-0.5 block select-all font-mono text-sm text-slate-900">
            {admin.codigo ?? "Sin código (cuenta heredada)"}
          </code>
          <p className="mt-1 text-xs text-slate-500">
            Sirve para iniciar sesión en la pestaña «Código de acceso». No se
            registra en el ledger.
          </p>
        </div>

        <div className="mt-2 grid gap-5 lg:grid-cols-2">
          <form onSubmit={guardar} className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-800">
              Datos de la cuenta
            </h3>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">
                Nombre completo
              </span>
              <input
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                required
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={activo}
                onChange={(event) => setActivo(event.target.checked)}
              />
              Cuenta activa
            </label>
            <button
              type="submit"
              disabled={ocupado}
              className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              Guardar administrador
            </button>
          </form>

          <div className="space-y-5">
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
                className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
              >
                Restablecer contraseña
              </button>
            </form>

            <div>
              <h3 className="text-sm font-semibold text-slate-800">
                Baja lógica
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Desactiva la cuenta sin borrar su historial.
              </p>
              <button
                type="button"
                onClick={baja}
                disabled={ocupado || !activo}
                className="mt-2 rounded-md border border-red-200 px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-60"
              >
                Desactivar administrador
              </button>
            </div>

            <div>
              <h3 className="text-sm font-semibold text-slate-800">
                Borrado definitivo
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                No se puede borrar la propia cuenta ni dejar la plataforma sin
                ningún admin activo.
              </p>
              <button
                type="button"
                onClick={borrar}
                disabled={ocupado}
                className="mt-2 rounded-md bg-red-700 px-3 py-2 text-sm font-medium text-white hover:bg-red-800 disabled:opacity-60"
              >
                Borrar administrador definitivamente
              </button>
            </div>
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
