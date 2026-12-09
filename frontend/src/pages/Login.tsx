import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "@/hooks/useAuth";
import { destinoInicial } from "@/lib/roles";

type Metodo = "email" | "codigo";

const RASGOS = [
  ["Planos y mediciones", "PDF o imagen, escala calibrada con una cota conocida."],
  ["Presupuesto", "Partidas con precio y desperdicio sobre lo medido."],
  ["Comprobaciones con evidencia", "Cada resultado guarda su regla y su fuente."],
  ["Predimensionado", "Calculadoras explicadas paso a paso."],
  ["Datos del estudio", "Todo queda en tu servidor; nada sale sin que lo dispares."],
];

export default function Login() {
  const { login, loginConCodigo } = useAuth();
  const navigate = useNavigate();
  const [metodo, setMetodo] = useState<Metodo>("codigo");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [codigo, setCodigo] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const cambiarMetodo = (nuevo: Metodo) => {
    setMetodo(nuevo);
    setError(null);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const currentUser =
        metodo === "email"
          ? await login(email, password)
          : await loginConCodigo(codigo);
      navigate(destinoInicial(currentUser), { replace: true });
    } catch {
      setError(
        metodo === "email"
          ? "Credenciales incorrectas o cuenta inactiva."
          : "Código incorrecto o cuenta inactiva.",
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="grid min-h-screen bg-fondo lg:grid-cols-[1.1fr_0.9fr]">
      <section className="flex flex-col justify-between border-b border-borde px-6 py-8 lg:border-b-0 lg:border-r lg:px-14 lg:py-14">
        <div>
          <div className="flex items-center gap-2.5">
            <img src="/logo.svg" alt="" className="h-9 w-9" />
            <span className="text-xl font-bold tracking-tight text-tinta">
              Terralia
            </span>
          </div>

          <h1 className="mt-8 max-w-[18ch] text-3xl font-extrabold leading-[1.12] tracking-tight text-tinta lg:mt-10 lg:text-5xl">
            Toda tu oficina técnica en un solo sitio:{" "}
            <span className="text-acento">expedientes, obra y papeleo</span>.
          </h1>

          <p className="mt-4 max-w-[52ch] text-sm leading-6 text-tinta-2">
            La app es tu oficina: panel, clientes, expedientes, órdenes,
            certificaciones, tareas, actas y licencias. Dentro de cada
            expediente se abre su mesa de obra.
          </p>

          <div className="mt-8 hidden max-w-xl gap-2.5 lg:grid">
            {RASGOS.map(([titulo, texto]) => (
              <div
                key={titulo}
                className="flex items-baseline gap-2.5 text-[13px] leading-5 text-tinta-2"
              >
                <span aria-hidden="true" className="text-acento">
                  —
                </span>
                <span>
                  <b className="font-semibold text-tinta">{titulo}</b> — {texto}
                </span>
              </div>
            ))}
          </div>
        </div>

        <p className="mt-8 hidden max-w-[60ch] text-xs leading-5 text-tinta-3 lg:block">
          Terralia es una herramienta de apoyo a la preparación de obra: no
          sustituye el proyecto visado, ni el control de calidad, ni el criterio
          del técnico responsable.
        </p>
      </section>

      <section className="flex items-center justify-center px-4 py-8 lg:py-10">
        <div className="w-full max-w-[400px] rounded-2xl border border-borde bg-panel p-7 shadow-[0_10px_30px_rgba(15,23,42,.12)] lg:p-8">
          <h2 className="text-lg font-semibold text-tinta">Entrar</h2>
          <p className="mt-1 text-[13px] text-tinta-2">
            Accede con tu código de acceso o con tu cuenta.
          </p>

          <div className="mt-5 flex border-b border-borde">
            <button
              type="button"
              onClick={() => cambiarMetodo("codigo")}
              className={
                metodo === "codigo"
                  ? "pestana pestana-activa flex-1"
                  : "pestana flex-1"
              }
            >
              Código de acceso
            </button>
            <button
              type="button"
              onClick={() => cambiarMetodo("email")}
              className={
                metodo === "email"
                  ? "pestana pestana-activa flex-1"
                  : "pestana flex-1"
              }
            >
              Email y contraseña
            </button>
          </div>

          <form onSubmit={handleSubmit} className="mt-4 space-y-3.5">
            {metodo === "email" ? (
              <>
                <label className="block">
                  <span className="campo-label">Email</span>
                  <input
                    type="email"
                    required
                    autoComplete="username"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    className="campo-input"
                    placeholder="admin@terralia.local"
                  />
                </label>

                <label className="block">
                  <span className="campo-label">Contraseña</span>
                  <input
                    type="password"
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    className="campo-input"
                    placeholder="••••••••"
                  />
                </label>
              </>
            ) : (
              <label className="block">
                <span className="campo-label">Código de acceso</span>
                <input
                  required
                  autoComplete="username"
                  spellCheck={false}
                  value={codigo}
                  onChange={(event) => setCodigo(event.target.value)}
                  className="campo-input font-mono uppercase tracking-wider"
                />
              </label>
            )}

            {error ? (
              <p className="aviso aviso-peligro" role="alert">
                {error}
              </p>
            ) : null}

            <button
              type="submit"
              disabled={loading}
              className="btn btn-primario w-full disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading ? "Iniciando sesión..." : "Entrar"}
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}
