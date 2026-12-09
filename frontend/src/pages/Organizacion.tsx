import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  Check,
  ExternalLink,
  FileText,
  Loader2,
  Play,
  RefreshCw,
  Volume2,
  Workflow,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
  ajustarCadencia,
  decidirPropuesta,
  descargarBoletin,
  etiquetaCadencia,
  lanzarCiclo,
  listarOrganizacion,
  mensajeOrganizacionError,
  obtenerCiclo,
} from "@/api/organizacion";
import { useAuth } from "@/hooks/useAuth";
import { ROLES_ESTUDIO_TITULAR } from "@/lib/roles";
import type {
  DepartamentoOrganizacion,
  PropuestaOrganizacion,
  TareaCiclo,
} from "@/types/organizacion";

const ESTADOS = ["pendiente", "aplicada", "descartada"] as const;

function fechaCorta(valor: string | null | undefined): string {
  if (!valor) {
    return "—";
  }
  const fecha = new Date(valor);
  if (Number.isNaN(fecha.getTime())) {
    return valor.slice(0, 16).replace("T", " ");
  }
  return fecha.toLocaleString("es-ES", {
    dateStyle: "short",
    timeStyle: "short",
  });
}

function sanitizarClave(clave: string): string {
  return clave.replace(/[^A-Za-z0-9_-]+/g, "-");
}

function urlSegura(url: unknown): string | null {
  if (typeof url !== "string") {
    return null;
  }
  try {
    const partes = new URL(url);
    return partes.protocol === "http:" || partes.protocol === "https:" ? url : null;
  } catch {
    return null;
  }
}

function textoItem(item: Record<string, unknown>, clave: string): string {
  const valor = item[clave];
  return valor === null || valor === undefined ? "" : String(valor);
}

function tituloPropuesta(propuesta: PropuestaOrganizacion): string {
  const item = propuesta.item;
  return (
    textoItem(item, "titulo") ||
    textoItem(item, "tramite") ||
    textoItem(item, "descripcion") ||
    textoItem(item, "resumen") ||
    propuesta.col
  );
}

function detallePropuesta(propuesta: PropuestaOrganizacion): string {
  return (
    textoItem(propuesta.item, "descripcion") ||
    textoItem(propuesta.item, "resumen") ||
    textoItem(propuesta.item, "detalle") ||
    textoItem(propuesta.item, "notas")
  );
}

function metaPropuesta(propuesta: PropuestaOrganizacion): string[] {
  const item = propuesta.item;
  return [
    textoItem(item, "fecha"),
    textoItem(item, "vence") ? `vence ${textoItem(item, "vence")}` : "",
    textoItem(item, "cliente"),
    textoItem(item, "tipo"),
  ].filter(Boolean);
}

function MotorEstado({ motor }: { motor: { grok: boolean; modelo: string | null; respaldo: string | null } }) {
  if (motor.grok) {
    return (
      <span
        data-testid="motor-estado"
        className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800"
      >
        <Check className="h-3 w-3" /> Grok · {motor.modelo} · búsqueda web y X
      </span>
    );
  }
  if (motor.respaldo) {
    return (
      <span
        data-testid="motor-estado"
        className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-900"
      >
        Respaldo {motor.respaldo} · sin búsquedas externas · sin Grok
      </span>
    );
  }
  return (
    <span
      data-testid="motor-estado"
      className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700"
    >
      Sin modelo: solo hechos calculados · sin Grok
    </span>
  );
}

function TareaCicloFila({ tarea }: { tarea: TareaCiclo }) {
  const fuentes = (tarea.fuentes ?? []).filter((fuente) => urlSegura(fuente.url));
  return (
    <div className="rounded-md border border-slate-200 p-2" data-testid={`ciclo-tarea-${tarea.clave}`}>
      <p className="text-xs font-semibold text-slate-800">{tarea.etiqueta}</p>
      {!tarea.ok && tarea.error ? (
        <p className="mt-1 text-xs font-medium text-amber-800">{tarea.error}</p>
      ) : null}
      {tarea.aviso ? <p className="mt-1 text-xs text-slate-500">{tarea.aviso}</p> : null}
      {tarea.hechos && tarea.hechos.length ? (
        <ul className="mt-1 list-disc pl-5 text-xs text-slate-700">
          {tarea.hechos.map((hecho, indice) => (
            <li key={`${tarea.clave}-hecho-${indice}`}>{hecho}</li>
          ))}
        </ul>
      ) : null}
      {tarea.texto ? (
        <p className="mt-1 whitespace-pre-wrap text-xs text-slate-700">{tarea.texto}</p>
      ) : null}
      {tarea.sinFuentes ? (
        <p className="mt-1 text-xs font-medium text-amber-800">
          Sin fuentes verificables: no tomar como hecho.
        </p>
      ) : null}
      {fuentes.length ? (
        <p className="mt-1 text-xs text-slate-500">
          Fuentes:{" "}
          {fuentes.map((fuente, indice) => (
            <span key={`${fuente.url}-${indice}`}>
              {indice > 0 ? " · " : ""}
              <a
                href={fuente.url}
                target="_blank"
                rel="noopener noreferrer"
                className="text-sky-700 underline"
              >
                {fuente.titulo || fuente.url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 60)}
              </a>
            </span>
          ))}
        </p>
      ) : null}
      {tarea.propuestas ? (
        <p className="mt-1 text-xs text-slate-500">
          → {tarea.propuestas} propuesta(s) a la bandeja
        </p>
      ) : null}
    </div>
  );
}

function DepartamentoTarjeta({
  departamento,
  titular,
  onCadencia,
  onLanzar,
  lanzando,
}: {
  departamento: DepartamentoOrganizacion;
  titular: boolean;
  onCadencia: (clave: string, direccion: "subir" | "bajar") => void;
  onLanzar: (departamento: string) => void;
  lanzando: boolean;
}) {
  return (
    <article
      data-testid={`departamento-${departamento.id}`}
      className="rounded-lg border border-slate-200 bg-white p-3"
    >
      <header className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <span aria-hidden className="text-lg">
            {departamento.icono}
          </span>
          <div>
            <h3 className="text-sm font-semibold text-slate-900">{departamento.nombre}</h3>
            <p className="text-xs text-slate-500">{departamento.mision}</p>
          </div>
        </div>
        {titular ? (
          <button
            type="button"
            data-testid={`btn-ciclo-dep-${departamento.id}`}
            title="Ejecutar solo este departamento (ignora cadencias)"
            onClick={() => onLanzar(departamento.id)}
            disabled={lanzando}
            className="rounded border border-slate-300 p-1 text-slate-600 disabled:opacity-50"
          >
            <Play className="h-3 w-3" />
          </button>
        ) : null}
      </header>
      <ul className="mt-2 space-y-1">
        {departamento.tareas.map((tarea) => (
          <li key={tarea.clave} className="flex flex-wrap items-center gap-1 text-xs">
            <span className="text-slate-700">{tarea.etiqueta}</span>
            <span className="text-slate-500">
              · {etiquetaCadencia(tarea.cadencia)}
              {tarea.por ? ` · por ${tarea.por}` : ""} ·{" "}
              {tarea.ultima ? fechaCorta(tarea.ultima) : "nunca"}
            </span>
            {titular ? (
              <span className="inline-flex gap-1">
                <button
                  type="button"
                  data-testid={`btn-cadencia-subir-${sanitizarClave(tarea.clave)}`}
                  title={`Subir cadencia de ${tarea.clave}`}
                  onClick={() => onCadencia(tarea.clave, "subir")}
                  className="rounded border border-slate-300 p-0.5 text-slate-600"
                >
                  <ArrowUp className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  data-testid={`btn-cadencia-bajar-${sanitizarClave(tarea.clave)}`}
                  title={`Bajar cadencia de ${tarea.clave}`}
                  onClick={() => onCadencia(tarea.clave, "bajar")}
                  className="rounded border border-slate-300 p-0.5 text-slate-600"
                >
                  <ArrowDown className="h-3 w-3" />
                </button>
              </span>
            ) : null}
          </li>
        ))}
      </ul>
    </article>
  );
}

export default function Organizacion() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [filtro, setFiltro] = useState<(typeof ESTADOS)[number]>("pendiente");
  const [departamento, setDepartamento] = useState("");
  const [forzar, setForzar] = useState(false);
  const [cicloAbierto, setCicloAbierto] = useState<string | null>(null);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const titular = user
    ? ROLES_ESTUDIO_TITULAR.includes(user.role)
    : false;

  const consulta = useQuery({
    queryKey: ["organizacion"],
    queryFn: listarOrganizacion,
    retry: false,
  });

  // Sondeo explícito: el ciclo corre en segundo plano y la página debe ver el
  // paso de «en curso» a «último ciclo» sin que el usuario recargue. No se
  // usa ``refetchInterval`` porque depende del foco de la ventana, que en
  // navegadores automatizados no es fiable.
  useEffect(() => {
    const intervalo = window.setInterval(() => {
      void queryClient.invalidateQueries({ queryKey: ["organizacion"] });
    }, 3000);
    return () => window.clearInterval(intervalo);
  }, [queryClient]);

  const datos = consulta.data;
  const ciclos = datos?.ciclos ?? [];
  const cicloId =
    cicloAbierto && ciclos.includes(cicloAbierto) ? cicloAbierto : ciclos[0] ?? null;
  const detalle = useQuery({
    queryKey: ["organizacion", "ciclo", cicloId],
    queryFn: () => obtenerCiclo(cicloId as string),
    enabled: Boolean(cicloId),
    retry: false,
  });

  const aviso = (texto: string) => {
    setError(null);
    setMensaje(texto);
  };
  const fallo = (causa: unknown) => {
    setMensaje(null);
    setError(mensajeOrganizacionError(causa));
  };

  const refrescar = async () => {
    await queryClient.invalidateQueries({ queryKey: ["organizacion"] });
  };

  const refrescarManual = async () => {
    setOcupado(true);
    try {
      await refrescar();
    } catch (causa) {
      fallo(causa);
    } finally {
      setOcupado(false);
    }
  };

  const lanzar = async (solo: string | null) => {
    setOcupado(true);
    try {
      await lanzarCiclo(solo, forzar);
      aviso(
        solo
          ? `Ciclo de ${solo} lanzado. Se actualizará solo.`
          : "Ciclo lanzado. Se actualizará solo.",
      );
      await refrescar();
    } catch (causa) {
      fallo(causa);
    } finally {
      setOcupado(false);
    }
  };

  const decidir = async (id: string, accion: "aplicar" | "descartar") => {
    setOcupado(true);
    try {
      await decidirPropuesta(id, accion);
      aviso(accion === "aplicar" ? "Aplicada: registro creado." : "Descartada.");
      await refrescar();
    } catch (causa) {
      fallo(causa);
    } finally {
      setOcupado(false);
    }
  };

  const cadencia = async (clave: string, direccion: "subir" | "bajar") => {
    setOcupado(true);
    try {
      const resultado = await ajustarCadencia(clave, direccion);
      aviso(
        resultado.sinCambio
          ? `Sin cambio: ${resultado.motivo ?? "ya está en el tope"}`
          : `Cadencia de «${clave}»: ${resultado.de} → ${resultado.a}`,
      );
      await refrescar();
    } catch (causa) {
      fallo(causa);
    } finally {
      setOcupado(false);
    }
  };

  const imprimir = (texto: string) => {
    const ventana = window.open("", "_blank", "noopener,noreferrer");
    if (!ventana) {
      setError("El navegador bloqueó la ventana de impresión.");
      return;
    }
    const titulo = ventana.document.createElement("h1");
    titulo.textContent = "Boletín de dirección";
    const cuerpo = ventana.document.createElement("pre");
    cuerpo.style.whiteSpace = "pre-wrap";
    cuerpo.style.fontFamily = "inherit";
    cuerpo.textContent = texto;
    ventana.document.body.append(titulo, cuerpo);
    ventana.print();
  };

  const boletinPdf = async () => {
    if (!datos?.boletin?.texto) {
      return;
    }
    setOcupado(true);
    try {
      const binario = await descargarBoletin(
        (datos.boletin.fin ?? new Date().toISOString()).slice(0, 10),
        datos.boletin.texto,
        datos.boletin.motor,
      );
      const url = URL.createObjectURL(binario);
      const enlace = document.createElement("a");
      enlace.href = url;
      enlace.download = "boletin-direccion.pdf";
      document.body.appendChild(enlace);
      enlace.click();
      enlace.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      aviso("Boletín descargado.");
    } catch (causa) {
      setError(mensajeOrganizacionError(causa));
      imprimir(datos.boletin.texto);
    } finally {
      setOcupado(false);
    }
  };

  const hablar = () => {
    const texto = datos?.boletin?.texto;
    if (!texto || !("speechSynthesis" in window)) {
      return;
    }
    const sintesis = window.speechSynthesis;
    if (sintesis.speaking || sintesis.pending) {
      sintesis.cancel();
      return;
    }
    const locucion = new SpeechSynthesisUtterance(
      texto.replace(/[*_#`>|[\]]/g, "").slice(0, 2000),
    );
    locucion.lang = "es-ES";
    locucion.rate = 1.05;
    sintesis.speak(locucion);
  };

  const propuestas = useMemo(() => {
    const lista = datos?.bandeja ?? [];
    return lista.filter((propuesta) => propuesta.estado === filtro);
  }, [datos?.bandeja, filtro]);

  if (consulta.isLoading) {
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Loader2 className="h-4 w-4 animate-spin" /> Cargando la organización…
      </div>
    );
  }

  if (consulta.isError || !datos) {
    return (
      <div className="space-y-3" data-testid="organizacion-page">
        <p role="alert" data-testid="error-organizacion" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {consulta.isError ? mensajeOrganizacionError(consulta.error) : "No se pudo cargar la organización."}
        </p>
        <button
          type="button"
          onClick={() => void consulta.refetch()}
          className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm"
        >
          <RefreshCw className="h-4 w-4" /> Reintentar
        </button>
      </div>
    );
  }

  const pendientes = datos.bandeja.filter((propuesta) => propuesta.estado === "pendiente").length;
  const enCurso = datos.estado.enCurso;
  const ultimo = datos.estado.ultimoCiclo;

  return (
    <div className="space-y-4" data-testid="organizacion-page">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="inline-flex items-center gap-2 text-xl font-semibold text-slate-950">
            <Workflow className="h-5 w-5" /> Organización del estudio
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Equipo virtual de departamentos. La organización propone; una persona
            decide en la bandeja. Las cifras salen de hechos calculados en el
            servidor, nunca del modelo.
          </p>
        </div>
        <MotorEstado motor={datos.motor} />
      </header>

      <section className="rounded-lg border border-slate-200 bg-white p-3">
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-sm text-slate-700">
            Ciclo
            <select
              data-testid="select-departamento"
              value={departamento}
              onChange={(evento) => setDepartamento(evento.target.value)}
              className="ml-2 rounded-md border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">Todos los departamentos</option>
              {datos.departamentos.map((elemento) => (
                <option key={elemento.id} value={elemento.id}>
                  {elemento.nombre}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-flex items-center gap-1 text-sm text-slate-600">
            <input
              type="checkbox"
              checked={forzar}
              onChange={(evento) => setForzar(evento.target.checked)}
            />
            ignorar cadencias
          </label>
          {titular ? (
            <button
              type="button"
              data-testid="btn-ciclo"
              onClick={() => void lanzar(departamento || null)}
              disabled={Boolean(enCurso) || ocupado}
              className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
            >
              {enCurso ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {enCurso ? "Ciclo en curso…" : "Ejecutar ciclo"}
            </button>
          ) : (
            <span className="text-xs text-slate-500">
              Solo el estudio titular puede lanzar ciclos.
            </span>
          )}
          <button
            type="button"
            data-testid="btn-refrescar"
            onClick={() => void refrescarManual()}
            disabled={ocupado}
            className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 disabled:opacity-50"
          >
            <RefreshCw className="h-4 w-4" /> Actualizar
          </button>
        </div>
        <p className="mt-2 text-xs text-slate-500" data-testid="estado-ciclo">
          {ultimo
            ? `último ciclo ${fechaCorta(ultimo.fin)} · ${ultimo.llamadas} llamadas · ${ultimo.propuestas} propuestas · ${ultimo.errores} errores`
            : "aún sin ciclos"}
          {enCurso ? ` · trabajando desde ${fechaCorta(enCurso.inicio)}` : ""}
        </p>
      </section>

      {mensaje ? (
        <p data-testid="mensaje-organizacion" role="status" className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-900">
          {mensaje}
        </p>
      ) : null}
      {error ? (
        <p data-testid="error-organizacion" role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      <div className="grid gap-2 sm:grid-cols-3">
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-2xl font-semibold text-slate-950">{datos.departamentos.length}</p>
          <p className="text-xs text-slate-500">departamentos</p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-2xl font-semibold text-slate-950">{pendientes}</p>
          <p className="text-xs text-slate-500">propuestas por aprobar</p>
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-3">
          <p className="text-2xl font-semibold text-slate-950">{datos.ciclos.length}</p>
          <p className="text-xs text-slate-500">ciclos guardados</p>
        </div>
      </div>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900">Boletín de dirección</h2>
          {datos.boletin ? (
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                data-testid="btn-boletin-pdf"
                onClick={() => void boletinPdf()}
                disabled={ocupado}
                className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs text-slate-700 disabled:opacity-50"
              >
                <FileText className="h-3 w-3" /> PDF
              </button>
              {"speechSynthesis" in window ? (
                <button
                  type="button"
                  data-testid="btn-boletin-voz"
                  onClick={hablar}
                  className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs text-slate-700"
                >
                  <Volume2 className="h-3 w-3" /> Escuchar
                </button>
              ) : null}
            </div>
          ) : null}
        </div>
        {datos.boletin ? (
          <>
            <p className="mt-1 text-xs text-slate-500">
              {fechaCorta(datos.boletin.fin)}
              {datos.boletin.motor?.modelo ? ` · ${datos.boletin.motor.modelo}` : ""}
            </p>
            <p
              data-testid="boletin-texto"
              className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-800"
            >
              {datos.boletin.texto}
            </p>
          </>
        ) : (
          <p className="mt-2 text-sm text-slate-500">
            Sin boletín todavía. Ejecuta un ciclo o deja que lo haga el bucle.
          </p>
        )}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-900">
          Lo que la organización aprende de tus decisiones
        </h2>
        <div data-testid="aprendizajes-lista" className="mt-2 space-y-1">
          {datos.metricas.aprendizajes.length ? (
            datos.metricas.aprendizajes.map((aprendizaje, indice) => (
              <p key={`${aprendizaje.tipo}-${aprendizaje.skill}-${indice}`} className="text-sm text-slate-700">
                <span className="font-mono text-xs text-slate-500">[{aprendizaje.tipo}]</span>{" "}
                {aprendizaje.texto}
                {aprendizaje.accion && titular ? (
                  <button
                    type="button"
                    data-testid={`btn-aprendizaje-${aprendizaje.accion.direccion}-${sanitizarClave(aprendizaje.accion.clave)}`}
                    onClick={() =>
                      void cadencia(
                        aprendizaje.accion!.clave,
                        aprendizaje.accion!.direccion,
                      )
                    }
                    className="ml-2 rounded border border-slate-300 px-2 py-0.5 text-xs"
                  >
                    {aprendizaje.accion.direccion === "subir"
                      ? "⇧ subir cadencia"
                      : "⇩ bajar cadencia"}
                  </button>
                ) : null}
              </p>
            ))
          ) : (
            <p className="text-sm text-slate-500">
              {datos.metricas.progreso?.texto ?? "Aún sin patrones: decide propuestas para que aparezcan."}
            </p>
          )}
        </div>
        <div data-testid="cadencia-historial" className="mt-2 text-xs text-slate-500">
          {datos.historialCadencia.length
            ? datos.historialCadencia
                .slice()
                .reverse()
                .map((entrada) => (
                  <p key={`${entrada.t}-${entrada.clave}`}>
                    {fechaCorta(entrada.t)} · {entrada.clave}: {entrada.de} → {entrada.a}
                    {entrada.quien ? ` · ${entrada.quien}` : ""}
                  </p>
                ))
            : "Sin cambios de cadencia."}
        </div>
        {datos.metricas.skills.length ? (
          <details className="mt-2 text-xs text-slate-600">
            <summary>Ver los números de cada skill</summary>
            <table className="mt-1 w-full border-collapse text-left">
              <thead>
                <tr className="bg-slate-100 text-slate-600">
                  <th className="border border-slate-200 px-2 py-1">Skill</th>
                  <th className="border border-slate-200 px-2 py-1">Generadas</th>
                  <th className="border border-slate-200 px-2 py-1">Aplicadas</th>
                  <th className="border border-slate-200 px-2 py-1">Descartadas</th>
                  <th className="border border-slate-200 px-2 py-1">Pendientes</th>
                  <th className="border border-slate-200 px-2 py-1">Tasa</th>
                </tr>
              </thead>
              <tbody>
                {datos.metricas.skills.slice(0, 20).map((fila) => (
                  <tr key={fila.skill}>
                    <td className="border border-slate-200 px-2 py-1">{fila.skill}</td>
                    <td className="border border-slate-200 px-2 py-1">{fila.generadas}</td>
                    <td className="border border-slate-200 px-2 py-1">{fila.aplicadas}</td>
                    <td className="border border-slate-200 px-2 py-1">{fila.descartadas}</td>
                    <td className="border border-slate-200 px-2 py-1">{fila.pendientes}</td>
                    <td className="border border-slate-200 px-2 py-1">
                      {fila.tasaAplicacion === null ? "—" : `${fila.tasaAplicacion}%`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        ) : null}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-900">Bandeja de propuestas</h2>
        <div className="mt-2 flex flex-wrap gap-1" data-testid="bandeja-filtros">
          {ESTADOS.map((estado) => (
            <button
              key={estado}
              type="button"
              data-testid={`filtro-${estado}`}
              onClick={() => setFiltro(estado)}
              className={
                filtro === estado
                  ? "rounded-md bg-slate-900 px-3 py-1 text-xs font-medium text-white"
                  : "rounded-md px-3 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100"
              }
            >
              {estado}s ({datos.bandeja.filter((propuesta) => propuesta.estado === estado).length})
            </button>
          ))}
        </div>
        <div className="mt-3 space-y-2">
          {propuestas.length ? (
            propuestas.map((propuesta) => (
              <article
                key={propuesta.id}
                data-testid={`propuesta-${propuesta.id}`}
                className="rounded-md border border-slate-200 p-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="text-sm font-semibold text-slate-900">
                      <span className="mr-1 rounded bg-slate-100 px-1 py-0.5 text-xs text-slate-600">
                        {propuesta.col}
                      </span>
                      {tituloPropuesta(propuesta)}
                    </p>
                    <p className="text-xs text-slate-500">
                      {propuesta.departamento}
                      {metaPropuesta(propuesta).length
                        ? ` · ${metaPropuesta(propuesta).join(" · ")}`
                        : ""}
                    </p>
                    {detallePropuesta(propuesta) ? (
                      <p className="mt-1 whitespace-pre-wrap text-xs text-slate-700">
                        {detallePropuesta(propuesta)}
                      </p>
                    ) : null}
                  </div>
                  {propuesta.estado === "pendiente" ? (
                    <div className="flex gap-1">
                      <button
                        type="button"
                        data-testid={`btn-aplicar-${propuesta.id}`}
                        onClick={() => void decidir(propuesta.id, "aplicar")}
                        disabled={ocupado}
                        className="rounded bg-slate-900 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
                      >
                        Aplicar
                      </button>
                      <button
                        type="button"
                        data-testid={`btn-descartar-${propuesta.id}`}
                        onClick={() => void decidir(propuesta.id, "descartar")}
                        disabled={ocupado}
                        className="rounded border border-slate-300 px-2 py-1 text-xs disabled:opacity-50"
                      >
                        Descartar
                      </button>
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">
                      {propuesta.estado} · {fechaCorta(propuesta.decididoEn)}
                      {propuesta.decididoPor ? ` · ${propuesta.decididoPor}` : ""}
                    </p>
                  )}
                </div>
              </article>
            ))
          ) : (
            <p className="text-sm text-slate-500">Nada en «{filtro}».</p>
          )}
        </div>
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-semibold text-slate-900">Organigrama</h2>
        <div className="grid gap-2 lg:grid-cols-2">
          {datos.departamentos.map((elemento) => (
            <DepartamentoTarjeta
              key={elemento.id}
              departamento={elemento}
              titular={titular}
              onCadencia={(clave, direccion) => void cadencia(clave, direccion)}
              onLanzar={(id) => void lanzar(id)}
              lanzando={Boolean(enCurso) || ocupado}
            />
          ))}
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4" data-testid="ciclo-detalle">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-900">Detalle de ciclos</h2>
          {ciclos.length ? (
            <select
              data-testid="ciclo-select"
              value={cicloId ?? ""}
              onChange={(evento) => setCicloAbierto(evento.target.value)}
              className="rounded-md border border-slate-300 px-2 py-1 text-xs"
            >
              {ciclos.map((id) => (
                <option key={id} value={id}>
                  {id.slice(0, 8)}…
                </option>
              ))}
            </select>
          ) : null}
        </div>
        {detalle.isLoading ? (
          <p className="mt-2 inline-flex items-center gap-2 text-sm text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin" /> Cargando el ciclo…
          </p>
        ) : detalle.isError ? (
          <p role="alert" className="mt-2 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            {mensajeOrganizacionError(detalle.error)}
          </p>
        ) : detalle.data ? (
          <div className="mt-2 space-y-2">
            <p className="text-xs text-slate-500">
              {fechaCorta(detalle.data.ciclo.inicio)} → {fechaCorta(detalle.data.ciclo.fin)} ·{" "}
              {detalle.data.ciclo.llamadas ?? 0} llamadas ·{" "}
              {detalle.data.ciclo.investigacion ? "con búsqueda Grok" : "sin búsqueda externa"}
            </p>
            {detalle.data.ciclo.error ? (
              <p className="rounded-md bg-amber-50 px-2 py-1 text-xs text-amber-900">
                {detalle.data.ciclo.error}
              </p>
            ) : null}
            {detalle.data.ciclo.estado === "en_curso" ? (
              <p className="rounded-md bg-slate-50 px-2 py-1 text-xs text-slate-600">
                El ciclo está en curso: el informe aparecerá al terminar.
              </p>
            ) : null}
            {(detalle.data.ciclo.departamentos ?? [])
              .filter((departamentoCiclo) => departamentoCiclo.tareas.length)
              .map((departamentoCiclo) => (
                <details
                  key={departamentoCiclo.id}
                  className="rounded-md border border-slate-200 p-2"
                  open={departamentoCiclo.id === "secretaria"}
                >
                  <summary className="text-xs font-semibold text-slate-800">
                    {departamentoCiclo.icono} {departamentoCiclo.id} — {departamentoCiclo.resumen}
                  </summary>
                  <div className="mt-1 space-y-1">
                    {departamentoCiclo.tareas.map((tarea) => (
                      <TareaCicloFila key={tarea.clave} tarea={tarea} />
                    ))}
                  </div>
                </details>
              ))}
          </div>
        ) : (
          <p className="mt-2 text-sm text-slate-500">—</p>
        )}
      </section>

      <p className="inline-flex items-center gap-1 text-xs text-slate-500">
        <ExternalLink className="h-3 w-3" />
        Sin Grok no hay búsqueda externa: el ciclo sigue con hechos deterministas.
        Las propuestas se deciden siempre en la bandeja.
      </p>
    </div>
  );
}
