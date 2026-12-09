import { useState, type FormEvent } from "react";

import { mensajeErrorPlataforma } from "@/api/errores";
import {
  actualizarUsuarioEstudio,
  desactivarUsuarioEstudio,
  resetearPasswordEstudio,
} from "@/api/usuariosEstudio";
import { Modal } from "@/components/Modal";
import { DiferenciasRoles } from "@/components/DiferenciasRoles";
import { ROLES_USUARIO } from "@/lib/plataforma";
import { descripcionRol } from "@/lib/roles";
import type { RolEquipo, UsuarioEstudio } from "@/types/usuarios";

interface Props {
  usuario: UsuarioEstudio;
  onChanged: () => Promise<void> | void;
  onClose: () => void;
}

const ROLES_ASIGNABLES = ROLES_USUARIO.filter(
  (opcion) => opcion.valor !== "gestor",
);

export function GestionUsuarioEstudio({
  usuario,
  onChanged,
  onClose,
}: Props) {
  const [fullName, setFullName] = useState(usuario.full_name);
  const [role, setRole] = useState<RolEquipo>(usuario.role as RolEquipo);
  const [activo, setActivo] = useState(usuario.is_active);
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
      () =>
        actualizarUsuarioEstudio(usuario.id, {
          full_name: fullName,
          role,
          is_active: activo,
        }),
      "Usuario actualizado.",
    );
  };

  const guardarPassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await ejecutar(async () => {
      await resetearPasswordEstudio(usuario.id, password);
      setPassword("");
    }, "Contraseña restablecida.");
  };

  const baja = async () => {
    const confirmado = window.confirm(
      `¿Desactivar a ${usuario.email}? Dejará de poder iniciar sesión. No se borran sus datos.`,
    );
    if (!confirmado) {
      return;
    }
    const ok = await ejecutar(
      () => desactivarUsuarioEstudio(usuario.id),
      "Usuario desactivado.",
    );
    if (ok) {
      setActivo(false);
    }
  };

  const reactivar = async () => {
    const ok = await ejecutar(
      () => actualizarUsuarioEstudio(usuario.id, { is_active: true }),
      "Usuario reactivado.",
    );
    if (ok) {
      setActivo(true);
    }
  };

  return (
    <Modal
      titulo={`Gestionar ${usuario.email}`}
      descripcion="Usuario de tu estudio. No puedes cambiar su estudio ni borrarlo definitivamente."
      onClose={onClose}
      tamano="lg"
    >
      <div data-testid="gestion-usuario-estudio">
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
          <p className="text-xs font-medium text-slate-500">
            Código de acceso
          </p>
          <code
            data-testid="codigo-usuario-estudio"
            className="mt-0.5 block select-all font-mono text-sm text-slate-900"
          >
            {usuario.codigo ?? "Sin código (usuario heredado)"}
          </code>
          <p className="mt-1 text-xs text-slate-500">
            Es personal y sirve para iniciar sesión en la pestaña «Código de
            acceso».
          </p>
        </div>

        <div className="mt-2 grid gap-5 lg:grid-cols-2">
          <form onSubmit={guardar} className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-800">
              Datos y rol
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
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">
                Rol
              </span>
              <select
                value={role}
                onChange={(event) => setRole(event.target.value as RolEquipo)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              >
                {ROLES_ASIGNABLES.map((opcion) => (
                  <option key={opcion.valor} value={opcion.valor}>
                    {opcion.etiqueta}
                  </option>
                ))}
              </select>
              <span className="mt-1 block text-xs text-slate-500">
                {descripcionRol(role)}
              </span>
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
              Guardar usuario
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
              <h3 className="text-sm font-semibold text-slate-800">Baja</h3>
              <p className="mt-1 text-xs text-slate-500">
                Desactiva la cuenta sin borrar sus datos. Puedes reactivarla
                después.
              </p>
              <div className="mt-2 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={baja}
                  disabled={ocupado || !activo}
                  className="rounded-md border border-red-200 px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-60"
                >
                  Desactivar usuario
                </button>
                <button
                  type="button"
                  onClick={reactivar}
                  disabled={ocupado || activo}
                  className="rounded-md border border-emerald-200 px-3 py-2 text-sm font-medium text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
                >
                  Reactivar usuario
                </button>
              </div>
            </div>
          </div>
        </div>

        <DiferenciasRoles
          rolActual={role}
          incluirGestor={false}
          className="mt-4"
        />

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
