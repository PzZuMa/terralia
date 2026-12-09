import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import {
  ErrorFormulario,
  empresaFormulario,
  guardarSeccionFormulario,
  limpiarFormulario,
  loginFormulario,
  mensajeFormulario,
  obtenerDatosFormulario,
  tokenFormulario,
} from "@/api/formulariosPublico";
import type {
  CampoFormularioPublico,
  DefinicionFormulario,
  SeccionFormularioPublico,
  TipoFormulario,
} from "@/data/formularios";

interface MetaFormulario {
  completadas?: number;
  empresa?: string;
  actualizadoEn?: string;
  codigo?: string;
}

type DatosFormulario = Record<string, unknown>;
type Ediciones = Record<string, Record<string, unknown>>;

const clase = "campo-input";

function metaDe(datos: DatosFormulario): MetaFormulario {
  const meta = datos._meta;
  return typeof meta === "object" && meta !== null
    ? (meta as MetaFormulario)
    : {};
}

function seccionDe(
  datos: DatosFormulario,
  seccion: string,
): Record<string, unknown> {
  const valores = datos[seccion];
  return typeof valores === "object" && valores !== null
    ? (valores as Record<string, unknown>)
    : {};
}

function texto(valor: unknown): string {
  if (valor === null || valor === undefined) {
    return "";
  }
  return String(valor);
}

function lista(valor: unknown): string[] {
  return Array.isArray(valor)
    ? valor.filter((item): item is string => typeof item === "string")
    : [];
}

function Campo({
  seccion,
  campo,
  valor,
  onCambio,
}: {
  seccion: SeccionFormularioPublico;
  campo: CampoFormularioPublico;
  valor: unknown;
  onCambio: (valor: unknown) => void;
}) {
  const id = `campo-${seccion.id}-${campo.k}`;

  if (campo.t === "checklist") {
    const marcados = lista(valor);
    return (
      <fieldset className="space-y-1">
        <legend className="mb-1 block text-sm font-medium text-slate-700">
          {campo.l}
        </legend>
        {(campo.items ?? []).map((item, indice) => {
          const itemId = `${id}-${indice}`;
          const activo = marcados.includes(item);
          return (
            <label
              key={item}
              htmlFor={itemId}
              className="flex items-start gap-2 text-sm text-slate-700"
            >
              <input
                id={itemId}
                type="checkbox"
                checked={activo}
                onChange={() => {
                  onCambio(
                    activo
                      ? marcados.filter((marcado) => marcado !== item)
                      : [...marcados, item],
                  );
                }}
                className="mt-0.5"
              />
              <span>{item}</span>
            </label>
          );
        })}
      </fieldset>
    );
  }

  return (
    <label htmlFor={id} className="block">
      <span className="mb-1 block text-sm font-medium text-slate-700">
        {campo.l}
        {campo.req ? " *" : ""}
      </span>
      {campo.t === "select" ? (
        <select
          id={id}
          value={texto(valor)}
          required={campo.req}
          onChange={(evento) => onCambio(evento.target.value)}
          className={clase}
        >
          <option value="">—</option>
          {(campo.o ?? []).map((opcion) => (
            <option key={opcion} value={opcion}>
              {opcion}
            </option>
          ))}
        </select>
      ) : campo.t === "textarea" ? (
        <textarea
          id={id}
          rows={3}
          value={texto(valor)}
          required={campo.req}
          placeholder={campo.ph}
          onChange={(evento) => onCambio(evento.target.value)}
          className={clase}
        />
      ) : (
        <input
          id={id}
          type={campo.t === "number" ? "number" : "text"}
          step={campo.t === "number" ? "any" : undefined}
          value={texto(valor)}
          required={campo.req}
          placeholder={campo.ph}
          onChange={(evento) => onCambio(evento.target.value)}
          className={clase}
        />
      )}
    </label>
  );
}

/**
 * Wizard público de un formulario (diagnóstico o Formulario 2).
 *
 * No usa la sesión de plataforma ni `@/api/client`: el token del código vive
 * en su propia clave de localStorage y el cliente HTTP es `fetch`. El
 * progreso y el `_meta` vienen del servidor; aquí solo se pinta el formulario
 * y se guarda la sección actual.
 */
export default function FormularioPublico({
  tipo,
  definicion,
}: {
  tipo: TipoFormulario;
  definicion: DefinicionFormulario;
}) {
  const [token, setToken] = useState<string | null>(() =>
    tokenFormulario(tipo),
  );
  const [empresa, setEmpresa] = useState<string>(
    () => empresaFormulario(tipo) ?? "",
  );
  const [codigo, setCodigo] = useState("");
  const [ediciones, setEdiciones] = useState<Ediciones>({});
  const [paso, setPaso] = useState(0);
  const [completadas, setCompletadas] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [entrando, setEntrando] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const [finalizado, setFinalizado] = useState(false);

  const consulta = useQuery({
    queryKey: ["formulario-publico", tipo, token],
    queryFn: async () => {
      try {
        return await obtenerDatosFormulario(tipo);
      } catch (fallo) {
        if (fallo instanceof ErrorFormulario && fallo.status === 401) {
          limpiarFormulario(tipo);
        }
        throw fallo;
      }
    },
    enabled: Boolean(token),
    retry: false,
    staleTime: 0,
  });

  const sesionInvalida =
    consulta.error instanceof ErrorFormulario &&
    consulta.error.status === 401;
  const datos = consulta.data?.datos ?? {};
  const empresaMostrada = consulta.data?.empresa ?? empresa;
  const completadasMostradas =
    completadas ?? Number(metaDe(datos).completadas ?? 0);

  const valoresSeccion = (id: string): Record<string, unknown> => ({
    ...seccionDe(datos, id),
    ...(ediciones[id] ?? {}),
  });

  const entrar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    setError("");
    setEntrando(true);
    try {
      const respuesta = await loginFormulario(tipo, codigo);
      setEdiciones({});
      setPaso(0);
      setCompletadas(null);
      setFinalizado(false);
      setEmpresa(respuesta.empresa);
      setToken(respuesta.token);
      setCodigo("");
    } catch (fallo) {
      setError(mensajeFormulario(fallo));
    } finally {
      setEntrando(false);
    }
  };

  const cambiar = (seccion: string, clave: string, valor: unknown) => {
    setEdiciones((previas) => ({
      ...previas,
      [seccion]: {
        ...(previas[seccion] ?? {}),
        [clave]: valor,
      },
    }));
  };

  const guardar = async (): Promise<boolean> => {
    const seccion = definicion.secciones[paso];
    setGuardando(true);
    setError("");
    try {
      const respuesta = await guardarSeccionFormulario(
        tipo,
        seccion.id,
        valoresSeccion(seccion.id),
      );
      setCompletadas(respuesta.completadas);
      return true;
    } catch (fallo) {
      setError(mensajeFormulario(fallo));
      return false;
    } finally {
      setGuardando(false);
    }
  };

  const siguiente = async () => {
    if (!(await guardar())) {
      return;
    }
    if (paso < definicion.secciones.length - 1) {
      setPaso(paso + 1);
    } else {
      setFinalizado(true);
    }
  };

  const irA = async (indice: number) => {
    if (indice === paso || finalizado) {
      return;
    }
    if (!(await guardar())) {
      return;
    }
    setPaso(indice);
  };

  const salir = async () => {
    if (!(await guardar())) {
      return;
    }
    limpiarFormulario(tipo);
    setToken(null);
    setEdiciones({});
    setEmpresa("");
    setPaso(0);
    setCompletadas(null);
    setFinalizado(false);
    setError("");
  };

  if (!token || sesionInvalida) {
    return (
      <main className="obra-publica mx-auto flex min-h-screen max-w-md flex-col justify-center px-4">
        <div className="rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
          <p className="text-sm font-medium text-slate-500">
            Terralia · Formularios
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950">
            {definicion.titulo}
          </h1>
          <p className="mt-2 text-sm text-slate-500">
            Entra con el código que te ha facilitado tu estudio. No necesitas
            cuenta de la plataforma.
          </p>
          <form onSubmit={entrar} className="mt-5 space-y-4">
            <label htmlFor="codigo-formulario" className="block">
              <span className="mb-1 block text-sm font-medium text-slate-700">
                Código de acceso
              </span>
              <input
                id="codigo-formulario"
                type="text"
                autoComplete="off"
                required
                value={codigo}
                onChange={(evento) => setCodigo(evento.target.value)}
                className={clase}
              />
            </label>
            {sesionInvalida ? (
              <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
                La sesión ha caducado. Vuelve a entrar con tu código.
              </p>
            ) : null}
            {error ? (
              <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </p>
            ) : null}
            <button
              type="submit"
              disabled={entrando}
              className="w-full rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {entrando ? "Verificando..." : "Entrar"}
            </button>
          </form>
        </div>
      </main>
    );
  }

  if (consulta.isLoading) {
    return (
      <main className="obra-publica mx-auto flex min-h-screen max-w-3xl items-center justify-center px-4">
        <p className="text-sm text-slate-500">Cargando el formulario...</p>
      </main>
    );
  }

  if (consulta.error && !sesionInvalida) {
    return (
      <main className="obra-publica mx-auto flex min-h-screen max-w-3xl flex-col justify-center px-4">
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeFormulario(consulta.error)}
        </p>
      </main>
    );
  }

  const seccion = definicion.secciones[paso];
  const valores = valoresSeccion(seccion.id);

  return (
    <main className="obra-publica mx-auto max-w-5xl px-4 py-8">
      <header className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <p className="text-sm font-medium text-slate-500">
            Terralia · Formularios
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950">
            {definicion.titulo}
          </h1>
          <p className="mt-1 text-sm text-slate-500">{empresaMostrada}</p>
        </div>
        <button
          type="button"
          onClick={salir}
          disabled={guardando}
          className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
        >
          Guardar y salir
        </button>
      </header>

      {finalizado ? (
        <section className="mt-8 rounded-lg border border-emerald-200 bg-emerald-50 p-6">
          <h2 className="text-xl font-semibold text-emerald-900">
            {tipo === "diagnostico"
              ? "Diagnóstico completado"
              : "Formulario 2 completado"}
          </h2>
          <p className="mt-2 text-sm text-emerald-900">
            Gracias. Se han guardado {completadasMostradas} de{" "}
            {definicion.secciones.length} secciones. Puedes volver cuando
            quieras con el mismo código para revisarlas.
          </p>
          <button
            type="button"
            onClick={salir}
            className="mt-4 rounded-md bg-emerald-800 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700"
          >
            Guardar y cerrar
          </button>
        </section>
      ) : (
        <>
          <div className="mt-6 space-y-2">
            <div className="flex gap-1" aria-hidden="true">
              {definicion.secciones.map((item, indice) => (
                <span
                  key={item.id}
                  className={
                    indice < completadasMostradas
                      ? "h-2 flex-1 rounded-full bg-emerald-500"
                      : "h-2 flex-1 rounded-full bg-slate-200"
                  }
                />
              ))}
            </div>
            <p className="text-xs text-slate-500">
              {completadasMostradas} de {definicion.secciones.length} secciones
              completadas
            </p>
          </div>

          <div className="mt-6 grid gap-6 lg:grid-cols-[13rem_1fr]">
            <nav aria-label="Secciones" className="obra-sidebar h-fit">
              <ol className="space-y-1">
                {definicion.secciones.map((item, indice) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => irA(indice)}
                      disabled={guardando}
                      className={
                        indice === paso
                          ? "w-full rounded-md bg-slate-950 px-3 py-2 text-left text-sm font-medium text-white"
                          : "w-full rounded-md px-3 py-2 text-left text-sm text-slate-600 hover:bg-slate-100"
                      }
                    >
                      {item.titulo}
                    </button>
                  </li>
                ))}
              </ol>
            </nav>

            <section className="rounded-lg border border-slate-200 bg-white p-5">
              <h2 className="text-lg font-semibold text-slate-950">
                {seccion.titulo}
              </h2>
              <p className="mt-1 text-sm text-slate-500">
                {seccion.descripcion}
              </p>
              {seccion.preparar ? (
                <p className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                  <strong>Prepárate:</strong> {seccion.preparar}
                </p>
              ) : null}

              <div className="mt-5 space-y-4">
                {seccion.tipo === "checklist"
                  ? (seccion.items ?? []).map((item, indice) => (
                      <label
                        key={item}
                        htmlFor={`check-${seccion.id}-${indice}`}
                        className="flex items-start gap-2 text-sm text-slate-700"
                      >
                        <input
                          id={`check-${seccion.id}-${indice}`}
                          type="checkbox"
                          checked={valores[item] === true}
                          onChange={(evento) =>
                            cambiar(seccion.id, item, evento.target.checked)
                          }
                          className="mt-0.5"
                        />
                        <span>{item}</span>
                      </label>
                    ))
                  : null}
                {(seccion.tipo === "checklist"
                  ? (seccion.extras ?? [])
                  : (seccion.campos ?? [])
                ).map((campo) => (
                  <Campo
                    key={campo.k}
                    seccion={seccion}
                    campo={campo}
                    valor={valores[campo.k]}
                    onCambio={(valor) => cambiar(seccion.id, campo.k, valor)}
                  />
                ))}
              </div>

              {error ? (
                <p className="mt-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                  {error}
                </p>
              ) : null}

              <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
                <button
                  type="button"
                  onClick={async () => {
                    if (paso > 0 && (await guardar())) {
                      setPaso(paso - 1);
                    }
                  }}
                  disabled={paso === 0 || guardando}
                  className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                >
                  Anterior
                </button>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={guardar}
                    disabled={guardando}
                    className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                  >
                    {guardando ? "Guardando..." : "Guardar"}
                  </button>
                  <button
                    type="button"
                    onClick={siguiente}
                    disabled={guardando}
                    className="rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                  >
                    {paso === definicion.secciones.length - 1
                      ? "Finalizar"
                      : "Siguiente"}
                  </button>
                </div>
              </div>
            </section>
          </div>
        </>
      )}
    </main>
  );
}
