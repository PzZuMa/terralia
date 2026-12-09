import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, KeyRound, ShieldCheck, UserRound } from "lucide-react";
import { useLocation } from "react-router-dom";

import { mensajeErrorPlataforma } from "@/api/errores";
import {
  actualizarPerfil,
  cambiarPassword,
  obtenerMiAsiento,
} from "@/api/perfil";
import { useAuth } from "@/hooks/useAuth";
import {
  PREFERENCIAS_POR_DEFECTO,
  usePreferencias,
  type Densidad,
  type VistaTareas,
} from "@/lib/preferencias";
import { descripcionRol, etiquetaRol } from "@/lib/roles";

function fecha(valor: string | null): string {
  if (!valor) {
    return "—";
  }
  const fecha = new Date(valor);
  return Number.isNaN(fecha.getTime())
    ? valor
    : fecha.toLocaleString("es-ES", {
        dateStyle: "medium",
        timeStyle: "short",
      });
}

function CampoLectura({
  etiqueta,
  valor,
}: {
  etiqueta: string;
  valor: string;
}) {
  return (
    <label className="block">
      <span className="campo-label">{etiqueta}</span>
      <input value={valor} readOnly disabled className="campo-input" />
    </label>
  );
}

/**
 * Perfil autoservicio: datos personales, contraseña y preferencias de la
 * interfaz. Las preferencias son de este navegador; los datos y la contraseña
 * viven en el servidor y usan el token de la sesión.
 */
export default function Perfil() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const { pathname } = useLocation();
  const { preferencias, actualizar } = usePreferencias();
  const esPlataforma = pathname.startsWith("/plataforma");

  const [nombre, setNombre] = useState(user?.full_name ?? "");
  const [mensajeDatos, setMensajeDatos] = useState<string | null>(null);
  const [errorDatos, setErrorDatos] = useState<string | null>(null);

  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [repetir, setRepetir] = useState("");
  const [mensajePassword, setMensajePassword] = useState<string | null>(null);
  const [errorPassword, setErrorPassword] = useState<string | null>(null);

  const [densidad, setDensidad] = useState<Densidad>(preferencias.densidad);
  const [confirmarBorrado, setConfirmarBorrado] = useState(
    preferencias.confirmarBorrado,
  );
  const [vistaTareas, setVistaTareas] = useState<VistaTareas>(
    preferencias.vistaTareas,
  );
  const [mensajePreferencias, setMensajePreferencias] = useState<string | null>(
    null,
  );
  const [copiado, setCopiado] = useState(false);

  const asiento = useQuery({
    queryKey: ["asiento", "me"],
    queryFn: obtenerMiAsiento,
    enabled: Boolean(user?.asiento_id) && !esPlataforma,
    staleTime: 5 * 60 * 1000,
  });

  const datos = useMutation({
    mutationFn: () => actualizarPerfil(nombre.trim()),
    onSuccess: (usuario) => {
      queryClient.setQueryData(["auth", "me"], usuario);
      setNombre(usuario.full_name);
      setMensajeDatos("Datos personales guardados.");
      setErrorDatos(null);
    },
    onError: (err) => {
      setMensajeDatos(null);
      setErrorDatos(mensajeErrorPlataforma(err));
    },
  });

  const password = useMutation({
    mutationFn: () => cambiarPassword(actual, nueva),
    onSuccess: () => {
      setActual("");
      setNueva("");
      setRepetir("");
      setMensajePassword("Contraseña actualizada. La sesión sigue abierta.");
      setErrorPassword(null);
    },
    onError: (err) => {
      setMensajePassword(null);
      setErrorPassword(mensajeErrorPlataforma(err));
    },
  });

  const guardarDatos = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setMensajeDatos(null);
    setErrorDatos(null);
    if (!nombre.trim()) {
      setErrorDatos("El nombre visible no puede estar vacío.");
      return;
    }
    datos.mutate();
  };

  const guardarPassword = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setMensajePassword(null);
    setErrorPassword(null);
    if (!actual) {
      setErrorPassword("Escribe tu contraseña actual.");
      return;
    }
    if (nueva.length < 12) {
      setErrorPassword("La contraseña nueva debe tener al menos 12 caracteres.");
      return;
    }
    if (nueva !== repetir) {
      setErrorPassword("La contraseña nueva y su repetición no coinciden.");
      return;
    }
    password.mutate();
  };

  const guardarPreferencias = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    actualizar({ densidad, confirmarBorrado, vistaTareas });
    setMensajePreferencias("Preferencias guardadas en este navegador.");
  };

  const restablecerPreferencias = () => {
    setDensidad(PREFERENCIAS_POR_DEFECTO.densidad);
    setConfirmarBorrado(PREFERENCIAS_POR_DEFECTO.confirmarBorrado);
    setVistaTareas(PREFERENCIAS_POR_DEFECTO.vistaTareas);
    actualizar(PREFERENCIAS_POR_DEFECTO);
    setMensajePreferencias("Preferencias restablecidas.");
  };

  const copiarCodigo = async () => {
    if (!user?.codigo) {
      return;
    }
    try {
      await navigator.clipboard.writeText(user.codigo);
      setCopiado(true);
      window.setTimeout(() => setCopiado(false), 1500);
    } catch {
      // Sin permiso de portapapeles: el código sigue visible para copiarlo a mano.
    }
  };

  const rol = user?.role ?? "";
  const estudio = asiento.data;

  return (
    <section className="space-y-6" data-testid="perfil">
      <header>
        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-tinta-3">
          {esPlataforma ? "Backoffice" : "Oficina"}
        </p>
        <h1 className="mt-1 flex items-center gap-2 text-2xl font-bold tracking-tight text-tinta">
          <UserRound className="h-5 w-5 text-acento" />
          Perfil
        </h1>
        <p className="mt-1 max-w-2xl text-[13px] text-tinta-2">
          Tus datos de acceso, tu contraseña y las preferencias de esta
          interfaz. El email no cambia desde aquí: es tu identificador de
          acceso.
        </p>
      </header>

      <div className="grid gap-4 xl:grid-cols-2">
        <section className="panel-card p-5">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-tinta">
                Datos personales
              </h2>
              <p className="mt-1 text-xs text-tinta-3">
                {descripcionRol(rol)}
              </p>
            </div>
            <span className="rounded-full bg-panel-2 px-2.5 py-1 text-[11px] font-semibold text-tinta-2">
              {etiquetaRol(rol)}
            </span>
          </div>

          <form onSubmit={guardarDatos} className="mt-4 space-y-4">
            <label className="block">
              <span className="campo-label">Nombre visible</span>
              <input
                value={nombre}
                required
                onChange={(event) => setNombre(event.target.value)}
                className="campo-input"
              />
            </label>

            <div className="grid gap-4 sm:grid-cols-2">
              <CampoLectura etiqueta="Email" valor={user?.email ?? ""} />
              <CampoLectura
                etiqueta={esPlataforma ? "Tipo de cuenta" : "Estudio"}
                valor={
                  esPlataforma
                    ? "Administración de plataforma"
                    : estudio
                      ? `${estudio.codigo} · ${estudio.nombre}`
                      : asiento.isError
                        ? "No disponible"
                        : "Cargando…"
                }
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block">
                <span className="campo-label">Código de acceso</span>
                <div className="flex gap-2">
                  <input
                    value={user?.codigo ?? "—"}
                    readOnly
                    disabled
                    className="campo-input font-mono text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => void copiarCodigo()}
                    disabled={!user?.codigo}
                    className="btn shrink-0"
                    aria-label="Copiar código de acceso"
                  >
                    {copiado ? (
                      <Check className="h-4 w-4" />
                    ) : (
                      <Copy className="h-4 w-4" />
                    )}
                    {copiado ? "Copiado" : "Copiar"}
                  </button>
                </div>
              </label>
              <CampoLectura
                etiqueta="Último acceso"
                valor={fecha(user?.last_login ?? null)}
              />
            </div>

            {mensajeDatos ? (
              <p className="aviso aviso-ok">{mensajeDatos}</p>
            ) : null}
            {errorDatos ? (
              <p className="aviso aviso-peligro">{errorDatos}</p>
            ) : null}

            <button
              type="submit"
              disabled={datos.isPending}
              className="btn btn-primario disabled:opacity-60"
            >
              {datos.isPending ? "Guardando…" : "Guardar datos"}
            </button>
          </form>
        </section>

        <section className="panel-card p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold text-tinta">
            <KeyRound className="h-4 w-4 text-acento" />
            Seguridad
          </h2>
          <p className="mt-1 text-xs text-tinta-3">
            La contraseña se guarda hasheada en el servidor. No se muestran
            tokens ni hashes.
          </p>

          <form onSubmit={guardarPassword} noValidate className="mt-4 space-y-4">
            <label className="block">
              <span className="campo-label">Contraseña actual</span>
              <input
                type="password"
                value={actual}
                required
                autoComplete="current-password"
                onChange={(event) => setActual(event.target.value)}
                className="campo-input"
              />
            </label>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block">
                <span className="campo-label">Contraseña nueva</span>
                <input
                  type="password"
                  value={nueva}
                  required
                  minLength={12}
                  autoComplete="new-password"
                  onChange={(event) => setNueva(event.target.value)}
                  className="campo-input"
                />
              </label>
              <label className="block">
                <span className="campo-label">Repetir contraseña nueva</span>
                <input
                  type="password"
                  value={repetir}
                  required
                  minLength={12}
                  autoComplete="new-password"
                  onChange={(event) => setRepetir(event.target.value)}
                  className="campo-input"
                />
              </label>
            </div>
            <p className="text-[11px] text-tinta-3">
              Mínimo 12 caracteres. Cambiarla no cierra las sesiones abiertas.
            </p>

            {mensajePassword ? (
              <p className="aviso aviso-ok">{mensajePassword}</p>
            ) : null}
            {errorPassword ? (
              <p className="aviso aviso-peligro">{errorPassword}</p>
            ) : null}

            <button
              type="submit"
              disabled={password.isPending}
              className="btn btn-primario disabled:opacity-60"
            >
              {password.isPending ? "Cambiando…" : "Cambiar contraseña"}
            </button>
          </form>
        </section>
      </div>

      <section className="panel-card p-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-tinta">
              <ShieldCheck className="h-4 w-4 text-acento" />
              Preferencias de la interfaz
            </h2>
            <p className="mt-1 text-xs text-tinta-3">
              Se guardan en este navegador. No afectan a otros usuarios ni a
              otros dispositivos.
            </p>
          </div>
        </div>

        <form
          onSubmit={guardarPreferencias}
          className="mt-4 grid gap-4 lg:grid-cols-3"
        >
          <label className="block">
            <span className="campo-label">Densidad de las tablas</span>
            <select
              value={densidad}
              onChange={(event) =>
                setDensidad(event.target.value as Densidad)
              }
              className="campo-input"
            >
              <option value="comoda">Cómoda</option>
              <option value="compacta">Compacta</option>
            </select>
          </label>

          <label className="block">
            <span className="campo-label">Vista inicial de tareas</span>
            <select
              value={vistaTareas}
              onChange={(event) =>
                setVistaTareas(event.target.value as VistaTareas)
              }
              className="campo-input"
            >
              <option value="tablero">Tablero</option>
              <option value="lista">Lista</option>
            </select>
          </label>

          <label className="flex items-end gap-2 pb-2">
            <input
              type="checkbox"
              checked={confirmarBorrado}
              onChange={(event) => setConfirmarBorrado(event.target.checked)}
              className="h-4 w-4 rounded border-slate-300"
            />
            <span className="text-sm text-tinta-2">
              Pedir confirmación antes de borrar
            </span>
          </label>

          <div className="flex flex-wrap items-center gap-3 lg:col-span-3">
            <button
              type="submit"
              className="btn btn-primario"
            >
              Guardar preferencias
            </button>
            <button
              type="button"
              onClick={restablecerPreferencias}
              className="btn"
            >
              Restablecer
            </button>
            {mensajePreferencias ? (
              <span className="text-sm text-emerald-700">
                {mensajePreferencias}
              </span>
            ) : null}
          </div>
        </form>
      </section>
    </section>
  );
}
