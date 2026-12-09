import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  Check,
  ExternalLink,
  FileText,
  Loader2,
  RefreshCw,
  Scale,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { useState, type ReactNode } from "react";import { useSearchParams } from "react-router-dom";

import { listarExpedientes } from "@/api/oficina";
import { mensajeError } from "@/api/errores";
import {
  actualizarEvidencia,
  archivarEvidencia,
  borrarEvidencia,
  buscarJurisprudencia,
  estadoCorpus,
  estadoUrbaLex,
  listarEvidencias,
  listarNormas,
  mensajeUrbaLexError,
  obtenerCertificadoHtml,
  obtenerCertificadoJson,
  consultarNormativa,
  crearEvidencia,
  emitirCertificado,
  enlaceUrbaLex,
  verificarVigencia,
} from "@/api/urbalex";
import type { Expediente } from "@/types/oficina";
import type {
  CertificadoEmitido,
  EvidenciaNorm,
  FuenteNormativa,
  NormaOficial,
  RespuestaConsultaNormativa,
  ResultadoNormativo,
  VigenciaNorma,
} from "@/types/urbalex";

type Tab =
  | "chat"
  | "consulta"
  | "vigencia"
  | "certificados"
  | "jurisprudencia"
  | "evidencias"
  | "estado";

const TABS: Array<{ id: Tab; etiqueta: string }> = [
  { id: "chat", etiqueta: "Chat" },
  { id: "consulta", etiqueta: "Consulta" },
  { id: "vigencia", etiqueta: "Vigencia" },
  { id: "certificados", etiqueta: "Certificados" },
  { id: "jurisprudencia", etiqueta: "Jurisprudencia" },
  { id: "evidencias", etiqueta: "Evidencias" },
  { id: "estado", etiqueta: "Estado" },
];

const RE_NORMA = /^BOE-A-\d{4}-\d{1,8}$/;
const RE_ARTICULO = /^[\wáéíóúÁÉÍÓÚñÑ.-]{1,24}$/;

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

function avisoDe(error: unknown): string {
  return mensajeUrbaLexError(error);
}

function TextoConCitas({
  texto,
  urls,
}: {
  texto: string;
  urls: Record<string, string>;
}) {
  const partes: ReactNode[] = [];
  let ultimo = 0;
  let coincidencia: RegExpExecArray | null;
  const regexCita = /\[([A-Za-z0-9:_-]+)\]/g;
  while ((coincidencia = regexCita.exec(texto)) !== null) {
    if (coincidencia.index > ultimo) {
      partes.push(texto.slice(ultimo, coincidencia.index));
    }
    const id = coincidencia[1];
    const url = urls[id];
    partes.push(
      url ? (
        <a
          key={`${id}-${coincidencia.index}`}
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          className="font-mono text-[11px] text-sky-700 underline"
        >
          [{id}]
        </a>
      ) : (
        <span
          key={`${id}-${coincidencia.index}`}
          className="font-mono text-[11px] text-slate-500"
        >
          [{id}]
        </span>
      ),
    );
    ultimo = coincidencia.index + coincidencia[0].length;
  }
  partes.push(texto.slice(ultimo));
  return (
    <div className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
      {partes}
    </div>
  );
}

function TablaFuentes({ fuentes }: { fuentes: FuenteNormativa[] }) {
  if (!fuentes.length) {
    return (
      <p className="text-sm text-slate-500">
        Sin fragmentos recuperados: el servicio se abstiene y no se redacta una
        respuesta.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto" data-testid="consulta-fuentes">
      <table className="mt-2 w-full border-collapse text-left text-xs">
        <thead>
          <tr className="bg-slate-100 text-slate-600">
            <th className="border border-slate-200 px-2 py-1">Documento</th>
            <th className="border border-slate-200 px-2 py-1">Localizador</th>
            <th className="border border-slate-200 px-2 py-1">Fragmento</th>
            <th className="border border-slate-200 px-2 py-1">Fuente</th>
          </tr>
        </thead>
        <tbody>
          {fuentes.map((fuente) => (
            <tr key={fuente.evidence_id} className="align-top">
              <td className="border border-slate-200 px-2 py-1">
                {fuente.title || fuente.document || "—"}
              </td>
              <td className="border border-slate-200 px-2 py-1">
                {fuente.locator || "—"}
              </td>
              <td className="border border-slate-200 px-2 py-1">
                {fuente.excerpt}
              </td>
              <td className="border border-slate-200 px-2 py-1">
                {fuente.source_url ? (
                  <a
                    href={fuente.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sky-700 underline"
                  >
                    {fuente.evidence_id}
                  </a>
                ) : (
                  <code>{fuente.evidence_id}</code>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EstadoServicio({
  cargando,
  error,
  version,
  release,
}: {
  cargando: boolean;
  error: boolean;
  version?: string | null;
  release?: string | null;
}) {
  if (cargando) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600">
        <Loader2 className="h-3 w-3 animate-spin" /> Comprobando servicio…
      </span>
    );
  }
  if (error) {
    return (
      <span
        data-testid="urbalex-estado"
        className="inline-flex items-center gap-1 rounded-full bg-red-50 px-3 py-1 text-xs font-medium text-red-700"
      >
        <AlertCircle className="h-3 w-3" /> Servicio no disponible — se
        muestra este estado, no se sustituye por otra fuente
      </span>
    );
  }
  return (
    <span
      data-testid="urbalex-estado"
      className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800"
    >
      <Check className="h-3 w-3" /> Servicio activo
      {version ? ` · ${version}` : ""}
      {release ? ` · ${release}` : ""}
    </span>
  );
}

function payloadConsulta(
  datos: RespuestaConsultaNormativa,
): Record<string, unknown> {
  return {
    pregunta_original: datos.pregunta_original,
    pregunta_usada: datos.pregunta_usada,
    normalizada: datos.normalizada,
    abstencion: datos.abstencion,
    result_type: datos.resultado.result_type,
    status: datos.resultado.status,
    confidence: datos.resultado.confidence,
    verification:
      datos.resultado.verification?.verification ??
      datos.resultado.verification?.estado ??
      null,
    checked_at: datos.resultado.verification?.checked_at ?? null,
    fuentes: datos.resultado.primary_evidence.map((fuente) => ({
      id: fuente.evidence_id,
      titulo: fuente.title ?? fuente.document,
      localizador: fuente.locator,
      extracto: fuente.excerpt,
      url: fuente.source_url,
    })),
  };
}

function PanelConsulta({
  chat,
  expediente,
}: {
  chat: boolean;
  expediente: Expediente | null;
}) {
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(5);
  const [datos, setDatos] = useState<RespuestaConsultaNormativa | null>(null);
  const [historial, setHistorial] = useState<Array<{ q: string; a: string }>>([]);
  const [error, setError] = useState<string | null>(null);
  const [guardando, setGuardando] = useState(false);
  const [guardada, setGuardada] = useState(false);
  const [cargando, setCargando] = useState(false);

  const consultar = async () => {
    const pregunta = q.trim();
    if (pregunta.length < 3 || pregunta.length > 1200) {
      setError("La consulta admite entre 3 y 1200 caracteres.");
      return;
    }
    if (limit < 1 || limit > 10) {
      setError("limit admite 1–10.");
      return;
    }
    setCargando(true);
    setError(null);
    setGuardada(false);
    try {
      const respuesta = await consultarNormativa(
        pregunta,
        limit,
        historial.slice(-3),
      );
      setDatos(respuesta);
      setHistorial((actual) =>
        [
          ...actual,
          {
            q: respuesta.pregunta_usada,
            a: respuesta.respuesta?.texto ?? "",
          },
        ].slice(-3),
      );
    } catch (fallo) {
      setError(avisoDe(fallo));
      setDatos(null);
    } finally {
      setCargando(false);
    }
  };

  const guardar = async () => {
    if (!datos) {
      return;
    }
    setGuardando(true);
    setError(null);
    try {
      await crearEvidencia({
        tipo: "consulta",
        expedienteId: expediente?.id ?? null,
        obraId: expediente?.obraId ?? null,
        norm_id: datos.resultado.primary_evidence[0]?.norm_id ?? null,
        article: datos.resultado.primary_evidence[0]?.article ?? null,
        resumen: datos.pregunta_usada.slice(0, 300),
        payload: payloadConsulta(datos),
      });
      setGuardada(true);
      await queryClient.invalidateQueries({
        queryKey: ["urbalex", "evidencias"],
      });
    } catch (fallo) {
      setError(avisoDe(fallo));
    } finally {
      setGuardando(false);
    }
  };

  return (
    <section className="space-y-3" data-testid="consulta-panel">
      {chat && historial.length > 0 ? (
        <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3">
          {historial.map((turno, indice) => (
            <div key={`${turno.q}-${indice}`} className="text-sm">
              <p className="font-medium text-slate-900">{turno.q}</p>
              {turno.a ? (
                <p className="mt-1 whitespace-pre-wrap text-slate-600">
                  {turno.a}
                </p>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
      <div className="space-y-2">
        <label className="block text-sm font-medium text-slate-700" htmlFor="urbalex-q">
          {chat ? "Pregunta al corpus normativo" : "Consulta documental"}
        </label>
        <textarea
          id="urbalex-q"
          data-testid="consulta-q"
          rows={3}
          value={q}
          onChange={(evento) => setQ(evento.target.value)}
          placeholder="p. ej. ¿Qué actuaciones y usos se permiten en suelo rústico?"
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
        />
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-slate-600">
            Resultados (1–10)
            <input
              type="number"
              min={1}
              max={10}
              value={limit}
              onChange={(evento) =>
                setLimit(Number.parseInt(evento.target.value, 10) || 5)
              }
              className="ml-2 w-16 rounded border border-slate-300 px-2 py-1 text-sm"
            />
          </label>
          <button
            type="button"
            data-testid="btn-consultar"
            onClick={() => void consultar()}
            disabled={cargando}
            className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {cargando ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {chat ? "Enviar" : "Consultar"}
          </button>
        </div>
      </div>

      {error ? (
        <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      {datos ? (
        <div className="space-y-3" data-testid="consulta-resultado">
          {datos.normalizada ? (
            <p className="text-xs text-slate-500" data-testid="consulta-normalizada">
              Interpretada como: «{datos.pregunta_usada}»
            </p>
          ) : null}
          {datos.abstencion ? (
            <div
              data-testid="consulta-abstencion"
              className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900"
            >
              <strong>El servicio se abstiene:</strong>{" "}
              {datos.resultado.answer ||
                datos.resultado.reason ||
                "no hay evidencia suficiente en el corpus para responder."}
            </div>
          ) : datos.respuesta?.citacion_valida && datos.respuesta.texto ? (
            <div className="rounded-md border border-slate-200 bg-white p-3">
              <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
                Respuesta redactada sobre las fuentes
              </p>
              <TextoConCitas
                texto={datos.respuesta.texto}
                urls={datos.respuesta.urls ?? {}}
              />
            </div>
          ) : (
            <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              {datos.respuesta?.detalle ||
                datos.aviso ||
                "No hay texto redactado: se muestran solo las fuentes extractivas."}
            </p>
          )}
          {datos.aviso ? (
            <p className="text-xs text-slate-500" data-testid="consulta-aviso">
              {datos.aviso}
            </p>
          ) : null}
          <TablaFuentes fuentes={datos.resultado.primary_evidence} />
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              data-testid="btn-guardar-evidencia"
              onClick={() => void guardar()}
              disabled={guardando || guardada}
              className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 disabled:opacity-50"
            >
              {guardando ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <FileText className="h-4 w-4" />
              )}
              {guardada
                ? "Guardada ✓"
                : expediente
                  ? "Guardar como evidencia del expediente"
                  : "Guardar como evidencia"}
            </button>
            {expediente ? (
              <span className="text-xs text-slate-500">
                Se ancla a {expediente.ref} · {expediente.titulo}
              </span>
            ) : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}

function PanelVigencia({
  normas,
  expediente,
}: {
  normas: NormaOficial[];
  expediente: Expediente | null;
}) {
  const queryClient = useQueryClient();
  const [norma, setNorma] = useState(normas[0]?.id ?? "");
  const [manual, setManual] = useState("");
  const [article, setArticle] = useState("");
  const [datos, setDatos] = useState<VigenciaNorma | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const [guardada, setGuardada] = useState(false);

  const comprobar = async () => {
    const identificador = (manual.trim() || norma).trim();
    if (!RE_NORMA.test(identificador)) {
      setError("Identificador BOE-A-año-número esperado.");
      return;
    }
    if (article.trim() && !RE_ARTICULO.test(article.trim())) {
      setError("El artículo no tiene un formato válido.");
      return;
    }
    setCargando(true);
    setError(null);
    setGuardada(false);
    try {
      setDatos(await verificarVigencia(identificador, article.trim() || undefined));
    } catch (fallo) {
      setError(avisoDe(fallo));
      setDatos(null);
    } finally {
      setCargando(false);
    }
  };

  const guardar = async () => {
    const identificador = (manual.trim() || norma).trim();
    if (!datos || !identificador) {
      return;
    }
    try {
      await crearEvidencia({
        tipo: "vigencia",
        expedienteId: expediente?.id ?? null,
        obraId: expediente?.obraId ?? null,
        norm_id: identificador,
        article: article.trim() || null,
        resumen: `${datos.derogada ? "DEROGADA · " : ""}${
          datos.title || identificador
        }`.slice(0, 300),
        payload: {
          verification: datos.verification,
          derogada: datos.derogada,
          afectaciones: datos.affectations,
          checked_at: datos.checked_at,
          status: datos.status_,
        },
      });
      setGuardada(true);
      await queryClient.invalidateQueries({
        queryKey: ["urbalex", "evidencias"],
      });
    } catch (fallo) {
      setError(avisoDe(fallo));
    }
  };

  return (
    <section className="space-y-3" data-testid="vigencia-panel">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm text-slate-700">
          Norma
          <select
            data-testid="vigencia-norma"
            value={norma}
            onChange={(evento) => setNorma(evento.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">— Elige una norma —</option>
            {normas.map((elemento) => (
              <option key={elemento.id} value={elemento.id}>
                {elemento.name || elemento.title || elemento.id}
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm text-slate-700">
          …o identificador manual
          <input
            data-testid="vigencia-manual"
            value={manual}
            onChange={(evento) => setManual(evento.target.value)}
            placeholder="BOE-A-2021-20916"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
        <label className="text-sm text-slate-700">
          Artículo (opcional)
          <input
            data-testid="vigencia-articulo"
            value={article}
            onChange={(evento) => setArticle(evento.target.value)}
            placeholder="72"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
        <div className="flex items-end">
          <button
            type="button"
            data-testid="btn-vigencia"
            onClick={() => void comprobar()}
            disabled={cargando}
            className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
          >
            {cargando ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Comprobar vigencia
          </button>
        </div>
      </div>

      <p className="text-xs text-slate-500">
        El estado publicado y la aplicabilidad al expediente son comprobaciones
        distintas: esto no acredita cumplimiento urbanístico de parcela alguna.
        Las modificaciones con efectos futuros no sustituyen la redacción
        vigente.
      </p>

      {error ? (
        <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      {datos ? (
        <div className="space-y-2 rounded-md border border-slate-200 bg-white p-3" data-testid="vigencia-resultado">
          <p className="text-sm font-semibold text-slate-900">
            {datos.title || (manual.trim() || norma)}
          </p>
          <p className="text-xs text-slate-500">
            verificación: {datos.verification || "—"} · comprobado:{" "}
            {datos.checked_at || "—"}
          </p>
          {datos.derogada ? (
            <p className="rounded-md bg-red-50 px-3 py-2 text-sm font-medium text-red-700">
              ⚠ El BOE publica esta disposición como DEROGADA. No se devuelve
              como normativa vigente.
            </p>
          ) : null}
          {datos.affectations.length ? (
            <div className="text-sm text-slate-700">
              <p className="font-medium">Afectaciones</p>
              <ul className="list-disc pl-5">
                {datos.affectations.map((afectacion) => (
                  <li key={afectacion}>{afectacion}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {datos.article_text ? (
            <pre className="whitespace-pre-wrap rounded bg-slate-50 p-2 text-xs text-slate-700">
              {datos.article_text}
            </pre>
          ) : null}
          {datos.warnings.length ? (
            <p className="text-xs text-amber-800">
              {datos.warnings.join(" · ")}
            </p>
          ) : null}
          <button
            type="button"
            data-testid="btn-guardar-vigencia"
            onClick={() => void guardar()}
            disabled={guardada}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 disabled:opacity-50"
          >
            {guardada ? "Evidencia guardada ✓" : "Guardar evidencia de vigencia"}
          </button>
        </div>
      ) : null}
    </section>
  );
}

function PanelCertificados({
  normas,
  expediente,
}: {
  normas: NormaOficial[];
  expediente: Expediente | null;
}) {
  const queryClient = useQueryClient();
  const [norma, setNorma] = useState(normas[0]?.id ?? "");
  const [article, setArticle] = useState("");
  const [certificado, setCertificado] = useState<CertificadoEmitido | null>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [json, setJson] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const [guardada, setGuardada] = useState(false);

  const emitir = async () => {
    if (!RE_NORMA.test(norma)) {
      setError("Elige una norma con identificador BOE-A-año-número.");
      return;
    }
    if (article.trim() && !RE_ARTICULO.test(article.trim())) {
      setError("El artículo no tiene un formato válido.");
      return;
    }
    setCargando(true);
    setError(null);
    setHtml(null);
    setJson(null);
    setGuardada(false);
    try {
      setCertificado(await emitirCertificado(norma, article.trim() || undefined));
    } catch (fallo) {
      setError(avisoDe(fallo));
      setCertificado(null);
    } finally {
      setCargando(false);
    }
  };

  const verHtml = async () => {
    if (!certificado) {
      return;
    }
    try {
      setHtml(await obtenerCertificadoHtml(certificado.certificate_id));
    } catch (fallo) {
      setError(avisoDe(fallo));
    }
  };

  const verJson = async () => {
    if (!certificado) {
      return;
    }
    try {
      setJson(
        JSON.stringify(
          await obtenerCertificadoJson(certificado.certificate_id),
          null,
          2,
        ),
      );
    } catch (fallo) {
      setError(avisoDe(fallo));
    }
  };

  const guardar = async () => {
    if (!certificado) {
      return;
    }
    try {
      await crearEvidencia({
        tipo: "certificado",
        expedienteId: expediente?.id ?? null,
        obraId: expediente?.obraId ?? null,
        norm_id: norma,
        article: article.trim() || null,
        certificado_id: certificado.certificate_id,
        resumen: `Certificado documental ${norma}${
          article.trim() ? ` art. ${article.trim()}` : ""
        }`,
        payload: {
          status: certificado.status,
          verification: certificado.verification,
          checked_at: certificado.checked_at,
          avisos: certificado.warnings,
        },
      });
      setGuardada(true);
      await queryClient.invalidateQueries({
        queryKey: ["urbalex", "evidencias"],
      });
    } catch (fallo) {
      setError(avisoDe(fallo));
    }
  };

  return (
    <section className="space-y-3" data-testid="certificados-panel">
      <p className="text-sm text-slate-600">
        <strong>Certificado documental de comprobación de vigencia.</strong>{" "}
        Cada emisión consulta de nuevo el BOE y conserva huellas. No es
        certificación administrativa, no lleva firma cualificada ni sello de
        tiempo cualificado, y no acredita aplicabilidad a parcela.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-sm text-slate-700">
          Norma
          <select
            data-testid="certificado-norma"
            value={norma}
            onChange={(evento) => setNorma(evento.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">— Elige una norma —</option>
            {normas.map((elemento) => (
              <option key={elemento.id} value={elemento.id}>
                {elemento.name || elemento.title || elemento.id}
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm text-slate-700">
          Artículo (opcional)
          <input
            data-testid="certificado-articulo"
            value={article}
            onChange={(evento) => setArticle(evento.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
      </div>
      <button
        type="button"
        data-testid="btn-certificado"
        onClick={() => void emitir()}
        disabled={cargando}
        className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
      >
        {cargando ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
        Emitir certificado
      </button>

      {error ? (
        <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}

      {certificado ? (
        <div className="space-y-2 rounded-md border border-slate-200 bg-white p-3" data-testid="certificado-resultado">
          <p className="text-sm text-slate-800">
            Emitido: <code>{certificado.certificate_id}</code>
          </p>
          <p className="text-xs text-slate-500">
            estado: {certificado.status || "—"} · verificación:{" "}
            {certificado.verification || "—"} · comprobado:{" "}
            {certificado.checked_at || "—"}
          </p>
          {certificado.warnings.length ? (
            <p className="text-xs text-amber-800">
              {certificado.warnings.join(" · ")}
            </p>
          ) : null}
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              data-testid="btn-certificado-html"
              onClick={() => void verHtml()}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-700"
            >
              Ver vista imprimible
            </button>
            <button
              type="button"
              data-testid="btn-certificado-json"
              onClick={() => void verJson()}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-700"
            >
              Ver JSON
            </button>
            <button
              type="button"
              data-testid="btn-guardar-certificado"
              onClick={() => void guardar()}
              disabled={guardada}
              className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 disabled:opacity-50"
            >
              {guardada ? "Evidencia guardada ✓" : "Guardar evidencia"}
            </button>
          </div>
          {html ? (
            <iframe
              title="Certificado documental"
              data-testid="certificado-html"
              sandbox=""
              srcDoc={html}
              className="h-96 w-full rounded border border-slate-200 bg-white"
            />
          ) : null}
          {json ? (
            <pre
              data-testid="certificado-json"
              className="max-h-64 overflow-auto rounded bg-slate-50 p-2 text-xs text-slate-700"
            >
              {json}
            </pre>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}

function PanelJurisprudencia({ expediente }: { expediente: Expediente | null }) {
  const queryClient = useQueryClient();
  const [q, setQ] = useState("licencias");
  const [datos, setDatos] = useState<ResultadoNormativo | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);
  const [guardada, setGuardada] = useState(false);

  const buscar = async () => {
    if (q.trim().length < 3) {
      setError("La consulta jurisprudencial es demasiado corta.");
      return;
    }
    setCargando(true);
    setError(null);
    setGuardada(false);
    try {
      setDatos(await buscarJurisprudencia(q.trim()));
    } catch (fallo) {
      setError(avisoDe(fallo));
      setDatos(null);
    } finally {
      setCargando(false);
    }
  };

  const guardar = async () => {
    if (!datos) {
      return;
    }
    try {
      await crearEvidencia({
        tipo: "jurisprudencia",
        expedienteId: expediente?.id ?? null,
        obraId: expediente?.obraId ?? null,
        resumen: `Jurisprudencia: ${q.trim()}`.slice(0, 300),
        payload: {
          q: q.trim(),
          abstencion: datos.abstencion,
          result_type: datos.result_type,
          fuentes: datos.primary_evidence.map((fuente) => ({
            id: fuente.evidence_id,
            titulo: fuente.title ?? fuente.document,
            localizador: fuente.locator,
            extracto: fuente.excerpt,
            url: fuente.source_url,
          })),
        },
      });
      setGuardada(true);
      await queryClient.invalidateQueries({
        queryKey: ["urbalex", "evidencias"],
      });
    } catch (fallo) {
      setError(avisoDe(fallo));
    }
  };

  return (
    <section className="space-y-3" data-testid="jurisprudencia-panel">
      <p className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">
        Cobertura limitada al listado público de primera página de urbanismo
        del CENDOJ: no es una búsqueda exhaustiva. Los resúmenes son
        editoriales; se conservan ECLI, órgano, fecha y enlace. Sin descarga
        masiva.
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-sm text-slate-700">
          Consulta jurisprudencial
          <input
            data-testid="jurisprudencia-q"
            value={q}
            onChange={(evento) => setQ(evento.target.value)}
            className="ml-2 rounded-md border border-slate-300 px-3 py-2 text-sm"
          />
        </label>
        <button
          type="button"
          data-testid="btn-jurisprudencia"
          onClick={() => void buscar()}
          disabled={cargando}
          className="inline-flex items-center gap-2 rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {cargando ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
          Buscar
        </button>
      </div>
      {error ? (
        <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {datos ? (
        <div className="space-y-2" data-testid="jurisprudencia-resultado">
          {datos.abstencion ? (
            <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              El servicio se abstiene:{" "}
              {datos.answer || "no hay resoluciones suficientes en la muestra."}
            </p>
          ) : (
            <p className="text-sm text-slate-700">
              {datos.result_type || "resultado"} · confianza:{" "}
              {datos.confidence ?? "—"}
            </p>
          )}
          <TablaFuentes fuentes={datos.primary_evidence} />
          <button
            type="button"
            data-testid="btn-guardar-jurisprudencia"
            onClick={() => void guardar()}
            disabled={guardada}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 disabled:opacity-50"
          >
            {guardada ? "Evidencia guardada ✓" : "Guardar evidencia"}
          </button>
        </div>
      ) : null}
    </section>
  );
}

function revisionTexto(evidencia: EvidenciaNorm): string {
  if (evidencia.revision_efectiva === "pendiente_revision") {
    return "revisar: el corpus cambió";
  }
  return evidencia.revision_efectiva;
}

function PanelEvidencias({
  evidencias,
  cargando,
  error,
  expediente,
  onRefrescar,
}: {
  evidencias: EvidenciaNorm[];
  cargando: boolean;
  error: string | null;
  expediente: Expediente | null;
  onRefrescar: () => Promise<void>;
}) {
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [errorAccion, setErrorAccion] = useState<string | null>(null);
  const [confirmando, setConfirmando] = useState<string | null>(null);
  const [certificadoHtml, setCertificadoHtml] = useState<{
    id: string;
    html: string;
  } | null>(null);

  const accion = async (trabajo: () => Promise<void>, exito: string) => {
    setMensaje(null);
    setErrorAccion(null);
    try {
      await trabajo();
      setMensaje(exito);
      await onRefrescar();
    } catch (fallo) {
      setErrorAccion(avisoDe(fallo));
    }
  };

  const verCertificado = async (evidencia: EvidenciaNorm) => {
    if (!evidencia.certificado_id) {
      return;
    }
    setErrorAccion(null);
    try {
      setCertificadoHtml({
        id: evidencia.id,
        html: await obtenerCertificadoHtml(evidencia.certificado_id),
      });
    } catch (fallo) {
      setErrorAccion(avisoDe(fallo));
    }
  };

  const pendientes = evidencias.filter(
    (evidencia) => evidencia.revision_efectiva === "pendiente_revision",
  ).length;

  return (
    <section className="space-y-3" data-testid="evidencias-panel">
      {pendientes > 0 ? (
        <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          <ShieldAlert className="mr-1 inline h-4 w-4" />
          {pendientes} evidencia(s) con revisión pendiente: el corpus cambió
          desde su emisión. Revisarlas no implica incumplimiento.
        </p>
      ) : null}
      {expediente ? (
        <p className="text-xs text-slate-500">
          Filtrando por {expediente.ref} · {expediente.titulo}
        </p>
      ) : (
        <p className="text-xs text-slate-500">
          Sin expediente activo: se muestran todas las evidencias del asiento.
        </p>
      )}
      {mensaje ? (
        <p
          data-testid="mensaje-evidencias"
          role="status"
          className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-900"
        >
          {mensaje}
        </p>
      ) : null}
      {errorAccion ? (
        <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {errorAccion}
        </p>
      ) : null}
      {error ? (
        <p role="alert" className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </p>
      ) : null}
      {cargando ? (
        <p className="inline-flex items-center gap-2 text-sm text-slate-500">
          <Loader2 className="h-4 w-4 animate-spin" /> Cargando evidencias…
        </p>
      ) : null}

      {!cargando && !error && evidencias.length === 0 ? (
        <div
          data-testid="evidencias-vacio"
          className="rounded-lg border border-dashed border-slate-300 px-4 py-8 text-center text-sm text-slate-500"
        >
          Sin evidencias todavía{expediente ? " en este expediente" : ""}.
          Consulta, comprueba vigencia o emite un certificado y guárdalo.
        </div>
      ) : null}

      {evidencias.length ? (
        <div className="overflow-x-auto" data-testid="evidencias-lista">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="bg-slate-100 text-slate-600">
                <th className="border border-slate-200 px-2 py-1">Fecha</th>
                <th className="border border-slate-200 px-2 py-1">Tipo</th>
                <th className="border border-slate-200 px-2 py-1">
                  Norma / contenido
                </th>
                <th className="border border-slate-200 px-2 py-1">Revisión</th>
                <th className="border border-slate-200 px-2 py-1">Acciones</th>
              </tr>
            </thead>
            <tbody>
              {evidencias.map((evidencia) => (
                <tr
                  key={evidencia.id}
                  data-testid={`evidencia-${evidencia.id}`}
                  className="align-top"
                >
                  <td className="border border-slate-200 px-2 py-1">
                    {fechaCorta(evidencia.creadoEn)}
                  </td>
                  <td className="border border-slate-200 px-2 py-1">
                    {evidencia.tipo}
                  </td>
                  <td className="border border-slate-200 px-2 py-1">
                    <p className="font-medium text-slate-800">
                      {evidencia.norm_id || evidencia.resumen || "—"}
                      {evidencia.article ? ` · art. ${evidencia.article}` : ""}
                    </p>
                    {evidencia.resumen ? (
                      <p className="text-slate-500">
                        {evidencia.resumen.slice(0, 120)}
                      </p>
                    ) : null}
                    {evidencia.archivo.length ? (
                      <p className="text-slate-500">
                        Archivado en Paperless ×{evidencia.archivo.length}
                      </p>
                    ) : null}
                  </td>
                  <td className="border border-slate-200 px-2 py-1">
                    {evidencia.revision_efectiva === "pendiente_revision" ? (
                      <span className="text-amber-800">
                        {revisionTexto(evidencia)}
                      </span>
                    ) : (
                      revisionTexto(evidencia)
                    )}
                  </td>
                  <td className="border border-slate-200 px-2 py-1">
                    <div className="flex flex-wrap gap-1">
                      {evidencia.revision_efectiva === "pendiente_revision" ? (
                        <button
                          type="button"
                          data-testid={`btn-revisada-${evidencia.id}`}
                          onClick={() =>
                            void accion(
                              async () => {
                                await actualizarEvidencia(evidencia.id, {
                                  revision: "revisada",
                                });
                              },
                              "Evidencia marcada como revisada.",
                            )
                          }
                          className="rounded border border-slate-300 px-2 py-1"
                        >
                          Revisada
                        </button>
                      ) : null}
                      <button
                        type="button"
                        data-testid={`btn-dossier-${evidencia.id}`}
                        onClick={() =>
                          void accion(
                            async () => {
                              await actualizarEvidencia(evidencia.id, {
                                dossier: !evidencia.dossier,
                              });
                            },
                            evidencia.dossier
                              ? "Evidencia quitada del dossier."
                              : "Evidencia añadida al dossier.",
                          )
                        }
                        className="rounded border border-slate-300 px-2 py-1"
                      >
                        {evidencia.dossier ? "Quitar dossier" : "Dossier"}
                      </button>
                      {evidencia.certificado_id ? (
                        <>
                          <button
                            type="button"
                            data-testid={`btn-certificado-evidencia-${evidencia.id}`}
                            onClick={() => void verCertificado(evidencia)}
                            className="rounded border border-slate-300 px-2 py-1"
                          >
                            Certificado
                          </button>
                          <button
                            type="button"
                            data-testid={`btn-archivar-${evidencia.id}`}
                            onClick={() =>
                              void accion(
                                async () => {
                                  await archivarEvidencia(evidencia.id);
                                },
                                "Certificado archivado en Paperless.",
                              )
                            }
                            className="rounded border border-slate-300 px-2 py-1"
                          >
                            Archivar
                          </button>
                        </>
                      ) : null}
                      {confirmando === evidencia.id ? (
                        <>
                          <button
                            type="button"
                            data-testid={`btn-confirmar-borrado-${evidencia.id}`}
                            onClick={() => {
                              setConfirmando(null);
                              void accion(
                                async () => {
                                  await borrarEvidencia(evidencia.id);
                                },
                                "Evidencia borrada. El certificado y su archivo no se tocan.",
                              );
                            }}
                            className="rounded border border-red-300 bg-red-50 px-2 py-1 text-red-700"
                          >
                            Confirmar borrado
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmando(null)}
                            className="rounded border border-slate-300 px-2 py-1"
                          >
                            Cancelar
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          data-testid={`btn-borrar-${evidencia.id}`}
                          onClick={() => setConfirmando(evidencia.id)}
                          title="Borrar evidencia (gate humano)"
                          className="rounded border border-slate-300 px-2 py-1 text-red-700"
                        >
                          <Trash2 className="inline h-3 w-3" /> Borrar
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {certificadoHtml ? (
        <div className="space-y-1">
          <p className="text-xs text-slate-500">
            Vista imprimible del certificado (sandbox: sin scripts).
          </p>
          <iframe
            title="Certificado de la evidencia"
            data-testid="certificado-evidencia-html"
            sandbox=""
            srcDoc={certificadoHtml.html}
            className="h-96 w-full rounded border border-slate-200 bg-white"
          />
          <button
            type="button"
            onClick={() => setCertificadoHtml(null)}
            className="rounded border border-slate-300 px-2 py-1 text-xs"
          >
            Cerrar vista
          </button>
        </div>
      ) : null}
    </section>
  );
}

export default function Normativa() {
  const [params, setParams] = useSearchParams();
  const expedienteId = params.get("expedienteId");
  const [tab, setTab] = useState<Tab>("chat");

  const expedientesQuery = useQuery({
    queryKey: ["oficina", "expedientes"],
    queryFn: listarExpedientes,
    retry: false,
  });
  const expedientes = expedientesQuery.data ?? [];
  const expediente =
    expedientes.find((elemento) => elemento.id === expedienteId) ?? null;

  const salud = useQuery({
    queryKey: ["urbalex", "salud"],
    queryFn: estadoUrbaLex,
    retry: false,
  });
  const normas = useQuery({
    queryKey: ["urbalex", "normas"],
    queryFn: listarNormas,
    retry: false,
  });
  const evidencias = useQuery({
    queryKey: ["urbalex", "evidencias", expedienteId ?? "todas"],
    queryFn: () => listarEvidencias(expedienteId),
    retry: false,
  });
  const corpus = useQuery({
    queryKey: ["urbalex", "sentinel"],
    queryFn: estadoCorpus,
    retry: false,
    enabled: tab === "estado",
  });
  const enlace = useQuery({
    queryKey: ["urbalex", "enlace"],
    queryFn: enlaceUrbaLex,
    retry: false,
  });
  const queryClient = useQueryClient();

  const refrescarEvidencias = async () => {
    await queryClient.invalidateQueries({ queryKey: ["urbalex", "evidencias"] });
  };

  const cambiarExpediente = (valor: string) => {
    const siguiente = new URLSearchParams(params);
    if (valor) {
      siguiente.set("expedienteId", valor);
    } else {
      siguiente.delete("expedienteId");
    }
    setParams(siguiente, { replace: true });
  };

  const listaNormas = normas.data ?? [];

  return (
    <div className="space-y-4" data-testid="normativa-page">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="inline-flex items-center gap-2 text-xl font-semibold text-slate-950">
            <Scale className="h-5 w-5" /> Normativa urbanística
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Andalucía y estatal, con fuentes verificadas. La consulta viaja por
            el conector privado del servidor: el navegador nunca recibe claves
            ni direcciones internas.
          </p>
        </div>
        <div className="flex flex-col items-end gap-2">
          <EstadoServicio
            cargando={salud.isLoading}
            error={salud.isError}
            version={salud.data?.version}
            release={salud.data?.release}
          />
          {enlace.data ? (
            <a
              href={enlace.data}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs text-sky-700 underline"
            >
              Abrir UrbaLex completo <ExternalLink className="h-3 w-3" />
            </a>
          ) : null}
        </div>
      </header>

      <section className="rounded-lg border border-slate-200 bg-white p-3">
        <label className="text-sm text-slate-700">
          Expediente activo (las evidencias se anclan a él)
          <select
            data-testid="expediente-activo"
            value={expedienteId ?? ""}
            onChange={(evento) => cambiarExpediente(evento.target.value)}
            className="ml-2 rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Sin expediente</option>
            {expedientes.map((elemento) => (
              <option key={elemento.id} value={elemento.id}>
                {elemento.ref} · {elemento.titulo}
              </option>
            ))}
          </select>
        </label>
        {expediente ? (
          <p className="mt-2 text-xs text-slate-500">
            {expediente.ref} · {expediente.titulo}
            {expediente.obraId
              ? ` · obra ${expediente.obraId.slice(0, 8)}…`
              : " · sin mesa de obra"}
          </p>
        ) : null}
      </section>

      <nav className="flex flex-wrap gap-1" data-testid="normativa-tabs">
        {TABS.map((elemento) => (
          <button
            key={elemento.id}
            type="button"
            data-testid={`tab-${elemento.id}`}
            onClick={() => setTab(elemento.id)}
            className={
              tab === elemento.id
                ? "rounded-md bg-slate-900 px-3 py-2 text-sm font-medium text-white"
                : "rounded-md px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-100"
            }
          >
            {elemento.etiqueta}
          </button>
        ))}
      </nav>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        {tab === "chat" ? (
          <PanelConsulta chat expediente={expediente} />
        ) : null}
        {tab === "consulta" ? (
          <PanelConsulta chat={false} expediente={expediente} />
        ) : null}
        {tab === "vigencia" ? (
          <PanelVigencia normas={listaNormas} expediente={expediente} />
        ) : null}
        {tab === "certificados" ? (
          <PanelCertificados normas={listaNormas} expediente={expediente} />
        ) : null}
        {tab === "jurisprudencia" ? (
          <PanelJurisprudencia expediente={expediente} />
        ) : null}
        {tab === "evidencias" ? (
          <PanelEvidencias
            evidencias={evidencias.data?.evidencias ?? []}
            cargando={evidencias.isLoading}
            error={
              evidencias.isError ? mensajeError(evidencias.error) : null
            }
            expediente={expediente}
            onRefrescar={refrescarEvidencias}
          />
        ) : null}
        {tab === "estado" ? (
          <div className="space-y-3" data-testid="estado-panel">
            {corpus.isLoading ? (
              <p className="inline-flex items-center gap-2 text-sm text-slate-500">
                <RefreshCw className="h-4 w-4 animate-spin" /> Consultando el
                corpus…
              </p>
            ) : corpus.isError ? (
              <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                sentinel no disponible: {mensajeUrbaLexError(corpus.error)}. Se
                muestra este estado; no se sustituye por otra fuente.
              </p>
            ) : corpus.data ? (
              <>
                <div className="grid gap-2 sm:grid-cols-3">
                  <div className="rounded-md border border-slate-200 p-3">
                    <p className="text-xs text-slate-500">Generación activa</p>
                    <p className="font-mono text-sm text-slate-900">
                      {corpus.data.generation || "—"}
                    </p>
                  </div>
                  <div className="rounded-md border border-slate-200 p-3">
                    <p className="text-xs text-slate-500">Fragmentos activos</p>
                    <p className="text-sm text-slate-900">
                      {corpus.data.active_nodes ?? "—"}
                    </p>
                  </div>
                  <div className="rounded-md border border-slate-200 p-3">
                    <p className="text-xs text-slate-500">Errores</p>
                    <p className="text-sm text-slate-900">
                      {corpus.data.errors.length}
                    </p>
                  </div>
                </div>
                <p className="text-xs text-slate-500">
                  Estado {corpus.data.status || "—"} · actualizado{" "}
                  {corpus.data.updated_at || "—"}
                </p>
                {corpus.data.catalogs.length ? (
                  <table className="w-full border-collapse text-left text-xs">
                    <thead>
                      <tr className="bg-slate-100 text-slate-600">
                        <th className="border border-slate-200 px-2 py-1">
                          Catálogo
                        </th>
                        <th className="border border-slate-200 px-2 py-1">
                          Estado
                        </th>
                        <th className="border border-slate-200 px-2 py-1">
                          Última comprobación
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {corpus.data.catalogs.map((catalogo) => (
                        <tr key={catalogo.id ?? "sin-id"}>
                          <td className="border border-slate-200 px-2 py-1">
                            {catalogo.id || "—"}
                          </td>
                          <td className="border border-slate-200 px-2 py-1">
                            {catalogo.status || "—"}
                            {catalogo.draft_detected
                              ? " · borrador detectado"
                              : ""}
                          </td>
                          <td className="border border-slate-200 px-2 py-1">
                            {catalogo.checked_at || "—"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : null}
                {corpus.data.changes.length ? (
                  <p className="text-xs text-slate-600">
                    Cambios: {corpus.data.changes.join(" · ")}
                  </p>
                ) : (
                  <p className="text-xs text-slate-500">
                    Sin cambios pendientes de activación.
                  </p>
                )}
                {corpus.data.errors.length ? (
                  <p className="text-xs text-amber-800">
                    Errores: {corpus.data.errors.join(" · ")}
                  </p>
                ) : null}
              </>
            ) : null}
            <p className="text-xs text-slate-500">
              Agente diario del corpus versionado. Consultar otro identificador
              BOE no lo incorpora a la vigilancia; BOJA y planeamiento municipal
              requieren conectores nuevos validados. CENDOJ tiene cobertura
              limitada y sin descarga masiva.
            </p>
          </div>
        ) : null}
      </section>
    </div>
  );
}
