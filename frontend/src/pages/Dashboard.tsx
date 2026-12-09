import { useState, type ReactNode } from "react";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Briefcase,
  Calculator,
  Clock,
  Download,
  FileSearch,
  FolderOpen,
  ListChecks,
  NotebookPen,
  PencilRuler,
  Plus,
  Sparkles,
  UserRound,
  Users,
} from "lucide-react";
import { Link } from "react-router-dom";

import { obtenerEstudioDatos } from "@/api/estudio";
import { mensajeError } from "@/api/errores";
import { descargarExportacion, exportarTodo } from "@/api/ex14";
import { obtenerPanel } from "@/api/panel";
import { useAuth } from "@/hooks/useAuth";
import { descargarBlob } from "@/lib/descargas";
import {
  ROLES_ECONOMIA,
  ROLES_ESTUDIO_TITULAR,
  ROLES_GESTION_USUARIOS,
} from "@/lib/roles";
import type {
  FilaCertificacionPanel,
  FilaExpedientePanel,
  FilaTareaPanel,
  FilaTramitePanel,
  MesCertificaciones,
} from "@/types/panel";

const eur0 = new Intl.NumberFormat("es-ES", {
  style: "currency",
  currency: "EUR",
  maximumFractionDigits: 0,
});

const eur2 = new Intl.NumberFormat("es-ES", {
  style: "currency",
  currency: "EUR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const numero = new Intl.NumberFormat("es-ES");

function dia(iso: string | null): string {
  return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}` : "sin fecha";
}

function Tarjeta({
  etiqueta,
  valor,
  detalle,
  alerta = false,
}: {
  etiqueta: string;
  valor: string | number;
  detalle?: string;
  alerta?: boolean;
}) {
  return (
    <div
      className={
        alerta
          ? "rounded-lg border border-red-200 bg-red-50 px-4 py-3"
          : "panel-card px-4 py-3"
      }
    >
      <p className="text-[11px] font-semibold uppercase tracking-[0.4px] text-tinta-3">
        {etiqueta}
      </p>
      <p
        className={
          alerta
            ? "mt-1 text-[22px] font-bold text-red-700"
            : "mt-1 text-[22px] font-bold text-acento"
        }
      >
        {valor}
      </p>
      {detalle ? <p className="mt-1 text-[11px] text-tinta-3">{detalle}</p> : null}
    </div>
  );
}

function Bloque({
  titulo,
  children,
}: {
  titulo: string;
  children: ReactNode;
}) {
  return (
    <section className="panel-card p-5">
      <h3 className="text-base font-semibold text-tinta">{titulo}</h3>
      <div className="mt-3 space-y-3 text-sm text-tinta-2">{children}</div>
    </section>
  );
}

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string | number }) {
  return (
    <div className="rounded-md bg-panel-2 px-3 py-2">
      <p className="text-[11px] uppercase tracking-wide text-tinta-3">{etiqueta}</p>
      <p className="text-base font-semibold text-tinta">{valor}</p>
    </div>
  );
}

function AccesoRapido({
  to,
  etiqueta,
  detalle,
  icono,
  primario = false,
}: {
  to: string;
  etiqueta: string;
  detalle: string;
  icono: ReactNode;
  primario?: boolean;
}) {
  return (
    <Link
      to={to}
      className={
        primario
          ? "group flex items-start gap-3 rounded-lg border border-acento/40 bg-acento/5 px-4 py-3 transition hover:border-acento hover:bg-acento/10"
          : "group flex items-start gap-3 rounded-lg border border-borde bg-panel px-4 py-3 transition hover:border-acento hover:bg-panel-2"
      }
    >
      <span
        className={
          primario
            ? "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-acento text-white"
            : "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-panel-2 text-acento"
        }
      >
        {icono}
      </span>
      <span className="min-w-0">
        <span className="flex items-center gap-1 text-sm font-semibold text-tinta">
          {etiqueta}
          <ArrowRight className="h-3.5 w-3.5 text-tinta-3 opacity-0 transition group-hover:opacity-100" />
        </span>
        <span className="mt-0.5 block text-xs leading-5 text-tinta-3">
          {detalle}
        </span>
      </span>
    </Link>
  );
}

function LineaTarea({ tarea }: { tarea: FilaTareaPanel }) {
  return (
    <li
      className={
        tarea.vencida
          ? "flex flex-wrap items-baseline gap-x-2 border-l-2 border-red-500 bg-red-50 px-2 py-1 text-red-800"
          : "flex flex-wrap items-baseline gap-x-2 border-l-2 border-slate-200 px-2 py-1"
      }
    >
      <span className="w-14 shrink-0 text-xs text-slate-500">
        {dia(tarea.vence)}
      </span>
      <span className="font-medium">{tarea.titulo}</span>
      {tarea.expediente ? (
        <span className="text-xs text-slate-500">({tarea.expediente})</span>
      ) : null}
      {tarea.vencida ? (
        <span className="rounded bg-red-100 px-1.5 py-0.5 text-xs font-medium text-red-700">
          vencida
        </span>
      ) : null}
    </li>
  );
}

function GraficoMeses({ meses }: { meses: MesCertificaciones[] }) {
  // Escala visual de las barras (presentación): las cifras llegan calculadas
  // del servidor y aquí solo se convierten en alturas de píxeles.
  const maximo = Math.max(
    1,
    ...meses.map((mes) => Math.max(mes.cobradas, mes.emitidas)),
  );
  const altura = (valor: number) =>
    Math.max(4, Math.round((valor / maximo) * 80));

  return (
    <div className="flex h-32 items-end gap-3 border-b border-slate-200 pb-2">
      {meses.map((mes) => (
        <div
          key={mes.mes}
          className="flex flex-1 flex-col items-center gap-1"
          title={`${mes.mes} · cobradas ${eur0.format(mes.cobradas)} · emitidas ${eur0.format(mes.emitidas)}`}
        >
          <div className="flex h-20 items-end gap-0.5">
            <div
              className="w-2 rounded-t bg-emerald-600"
              style={{ height: `${altura(mes.cobradas)}px` }}
            />
            <div
              className="w-2 rounded-t bg-amber-500"
              style={{ height: `${altura(mes.emitidas)}px` }}
            />
          </div>
          <span className="text-xs text-slate-500">{mes.mes.slice(5)}</span>
        </div>
      ))}
    </div>
  );
}

function LineaCobro({ cobro }: { cobro: FilaCertificacionPanel }) {
  return (
    <li className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-100 py-1 last:border-0">
      <span>
        <span className="font-medium">{cobro.numero}</span>
        {cobro.expediente ? (
          <span className="text-xs text-slate-500"> · {cobro.expediente}</span>
        ) : null}
      </span>
      <span className="text-xs text-slate-500">
        {dia(cobro.fecha)}
        {cobro.diasEmitida === null ? "" : ` · ${cobro.diasEmitida} días`}
      </span>
      <span className="font-medium text-slate-900">
        {eur2.format(cobro.importe)}
      </span>
    </li>
  );
}

function LineaTramite({ tramite }: { tramite: FilaTramitePanel }) {
  return (
    <li className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-100 py-1 last:border-0">
      <span>
        <span className="font-medium">{tramite.tramite}</span>
        {tramite.expediente ? (
          <span className="text-xs text-slate-500"> · {tramite.expediente}</span>
        ) : null}
      </span>
      <span className="text-xs font-medium text-amber-700">
        {tramite.diasDesdeSolicitud} días
      </span>
    </li>
  );
}

function LineaObra({ expediente }: { expediente: FilaExpedientePanel }) {
  return (
    <li className="flex flex-wrap items-baseline justify-between gap-2 border-b border-slate-100 py-1 last:border-0">
      <span>
        <span className="font-medium">{expediente.ref}</span> ·{" "}
        {expediente.titulo}
      </span>
      <span className="text-xs text-amber-700">
        {expediente.diasDesdeUltimaActa === null
          ? "sin actas"
          : `${expediente.diasDesdeUltimaActa} días`}
      </span>
    </li>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const [exportando, setExportando] = useState(false);
  const [mensajeExportacion, setMensajeExportacion] = useState<string | null>(
    null,
  );
  const [errorExportacion, setErrorExportacion] = useState<string | null>(null);

  const exportarZip = async () => {
    setExportando(true);
    setMensajeExportacion(null);
    setErrorExportacion(null);
    try {
      const datos = await exportarTodo();
      const blob = await descargarExportacion(datos.id);
      descargarBlob(blob, `terralia-export-${datos.id}.zip`);
      setMensajeExportacion(
        `ZIP descargado (${datos.tamanoKB} KB, ${datos.bc3} BC3). Descarga única.`,
      );
    } catch (fallo) {
      const codigo = mensajeError(fallo);
      setErrorExportacion(
        codigo === "ROL_SIN_ACCESO"
          ? "No tienes acceso a la exportación. Solo socio, estudio o gestor."
          : codigo,
      );
    } finally {
      setExportando(false);
    }
  };

  const panel = useQuery({
    queryKey: ["panel"],
    queryFn: obtenerPanel,
    // El panel se recalcula al volver a la vista: no sirve una foto de hace
    // 30 segundos (el defecto global) para un cuadro de mando.
    staleTime: 0,
    refetchOnMount: "always",
  });

  // Resumen NO económico del estudio: solo lo ve el estudio titular. El
  // bloque no recalcula nada; las rondas y el estado del Formulario 2 salen
  // del servidor.
  const puedeVerEstudio = user
    ? ROLES_ESTUDIO_TITULAR.includes(user.role)
    : false;
  const estudio = useQuery({
    queryKey: ["estudio-datos"],
    queryFn: obtenerEstudioDatos,
    enabled: puedeVerEstudio,
    staleTime: 0,
    refetchOnMount: "always",
  });

  const puedeEconomia = user ? ROLES_ECONOMIA.includes(user.role) : false;
  const puedeGestionarUsuarios = user
    ? ROLES_GESTION_USUARIOS.includes(user.role)
    : false;

  const datos = panel.data;

  return (
    <div className="space-y-8">
      <section>
        <p className="text-sm font-medium text-slate-500">Oficina</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight text-slate-950">
          Hola, {user?.full_name || user?.email}
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">
          El estado de la oficina, calculado en el servidor sobre los datos del
          asiento. El panel es de solo lectura.
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => void exportarZip()}
            disabled={exportando}
            className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
          >
            <Download className="h-4 w-4" />
            {exportando ? "Preparando…" : "Exportar todo (ZIP)"}
          </button>
          {mensajeExportacion ? (
            <span
              data-testid="mensaje-exportacion"
              role="status"
              className="text-sm text-emerald-700"
            >
              {mensajeExportacion}
            </span>
          ) : null}
        </div>
        {errorExportacion ? (
          <p
            role="alert"
            className="mt-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700"
          >
            {errorExportacion}
          </p>
        ) : null}
      </section>

      <section aria-labelledby="accesos-rapidos">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2
              id="accesos-rapidos"
              className="text-lg font-semibold tracking-tight text-slate-950"
            >
              Accesos rápidos
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Crea lo que viene y salta directo a tu trabajo del día.
            </p>
          </div>
          <Link
            to="/oficina/perfil"
            className="text-sm font-medium text-acento underline-offset-4 hover:underline"
          >
            Ver mi perfil
          </Link>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <AccesoRapido
            to="/oficina/clientes?nuevo=1"
            etiqueta="Nuevo cliente"
            detalle="Da de alta la ficha de contacto."
            icono={<Plus className="h-4 w-4" />}
            primario
          />
          <AccesoRapido
            to="/oficina/encargos?nuevo=1"
            etiqueta="Nuevo encargo"
            detalle="Lead, concurso o propuesta comercial."
            icono={<Briefcase className="h-4 w-4" />}
            primario
          />
          <AccesoRapido
            to="/oficina/expedientes?nuevo=1"
            etiqueta="Nuevo expediente"
            detalle="Abre la obra y enlaza cliente y datos."
            icono={<FolderOpen className="h-4 w-4" />}
            primario
          />
          <AccesoRapido
            to="/oficina/tareas?nuevo=1"
            etiqueta="Nueva tarea"
            detalle="Apunta el siguiente paso con vencimiento."
            icono={<ListChecks className="h-4 w-4" />}
            primario
          />
        </div>

        <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          <AccesoRapido
            to="/oficina/mesa"
            etiqueta="Mesa"
            detalle="Planos, mediciones y presupuesto."
            icono={<PencilRuler className="h-4 w-4" />}
          />
          <AccesoRapido
            to="/oficina/horas"
            etiqueta="Imputar horas"
            detalle="Rellena la hoja del día."
            icono={<Clock className="h-4 w-4" />}
          />
          <AccesoRapido
            to="/oficina/diario"
            etiqueta="Diario de obra"
            detalle="Visitas, incidencias y fotos."
            icono={<NotebookPen className="h-4 w-4" />}
          />
          <AccesoRapido
            to="/oficina/copiloto"
            etiqueta="Copiloto"
            detalle="Consulta el contexto del estudio."
            icono={<Sparkles className="h-4 w-4" />}
          />
          {puedeEconomia ? (
            <AccesoRapido
              to="/oficina/economia"
              etiqueta="Economía"
              detalle="Honorarios, costes y rentabilidad."
              icono={<Calculator className="h-4 w-4" />}
            />
          ) : null}
          {puedeVerEstudio ? (
            <AccesoRapido
              to="/oficina/datos-estudio"
              etiqueta="Datos del estudio"
              detalle="Diagnóstico y Formulario 2."
              icono={<FileSearch className="h-4 w-4" />}
            />
          ) : null}
          {puedeGestionarUsuarios ? (
            <AccesoRapido
              to="/oficina/usuarios"
              etiqueta="Equipo"
              detalle="Altas, roles y contraseñas."
              icono={<Users className="h-4 w-4" />}
            />
          ) : null}
          <AccesoRapido
            to="/oficina/perfil"
            etiqueta="Mi perfil"
            detalle="Datos, contraseña y preferencias."
            icono={<UserRound className="h-4 w-4" />}
          />
        </div>
      </section>

      {panel.isError ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeError(panel.error)}
        </p>
      ) : null}

      {panel.isLoading ? (
        <p className="text-sm text-slate-500">Cargando el panel...</p>
      ) : null}

      {datos ? (
        <>
          <section aria-labelledby="panel-oficina">
            <h2
              id="panel-oficina"
              className="text-lg font-semibold tracking-tight text-slate-950"
            >
              Panel de la oficina
            </h2>

            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <Tarjeta
                etiqueta="Expedientes"
                valor={numero.format(datos.tarjetas.expedientes)}
                detalle={`${numero.format(datos.tarjetas.enObra)} en obra`}
              />
              <Tarjeta
                etiqueta="Clientes"
                valor={numero.format(datos.tarjetas.clientes)}
              />
              <Tarjeta
                etiqueta="Encargos en juego"
                valor={numero.format(datos.tarjetas.encargosEnJuego)}
                detalle="lead y propuesta presentada"
              />
              <Tarjeta
                etiqueta="Ponderado"
                valor={eur0.format(datos.tarjetas.ponderado)}
                detalle={
                  datos.encargos.tasaExito === null
                    ? "sin ganados ni perdidos"
                    : `tasa de éxito ${datos.encargos.tasaExito}%`
                }
              />
              <Tarjeta
                etiqueta="Tareas abiertas"
                valor={numero.format(datos.tareas.abiertas)}
                detalle={`${numero.format(datos.tareas.vencidas)} vencidas · ${numero.format(
                  datos.tareas.proximas7dias,
                )} en 7 días`}
                alerta={datos.tareas.vencidas > 0}
              />
            </div>
          </section>

          <div className="grid gap-4 lg:grid-cols-2">
            <Bloque titulo="Certificaciones por mes">
              {datos.certificacionesPorMes.length ? (
                <>
                  <GraficoMeses meses={datos.certificacionesPorMes} />
                  <p className="flex flex-wrap gap-4 text-xs text-slate-500">
                    <span className="text-emerald-700">■ cobradas</span>
                    <span className="text-amber-700">■ emitidas pendientes</span>
                  </p>
                </>
              ) : (
                <p className="text-slate-500">
                  Todavía no hay certificaciones con fecha.
                </p>
              )}
            </Bloque>

            <Bloque titulo="Tareas próximas / vencidas">
              {datos.tareas.lista.length ? (
                <ul className="space-y-1">
                  {datos.tareas.lista.map((tarea) => (
                    <LineaTarea key={tarea.id ?? tarea.titulo} tarea={tarea} />
                  ))}
                </ul>
              ) : (
                <p className="text-slate-500">Sin tareas abiertas.</p>
              )}
              <p className="flex items-center gap-2 text-xs text-slate-500">
                <ListChecks className="h-3.5 w-3.5" />
                {datos.tareas.sinFecha} sin fecha · {datos.tareas.enCurso} en
                curso
              </p>
            </Bloque>
          </div>

          <section aria-labelledby="cobros-panel" className="space-y-3">
            <h2
              id="cobros-panel"
              className="text-lg font-semibold tracking-tight text-slate-950"
            >
              Cobros pendientes
            </h2>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
              <Tarjeta
                etiqueta="Total emitido"
                valor={eur2.format(datos.cobros.totalPendiente)}
                detalle={`${datos.cobros.emitidas} certificaciones emitidas`}
              />
              {(["0-30", "31-60", "61-90", ">90"] as const).map((tramo) => (
                <Tarjeta
                  key={tramo}
                  etiqueta={`${tramo} días`}
                  valor={eur0.format(datos.cobros.antiguedad[tramo] ?? 0)}
                  alerta={
                    tramo === ">90" && (datos.cobros.antiguedad[tramo] ?? 0) > 0
                  }
                />
              ))}
            </div>
            {datos.cobrosPendientes.length ? (
              <div className="rounded-lg border border-slate-200 bg-white p-5">
                <ul>
                  {datos.cobrosPendientes.map((cobro) => (
                    <LineaCobro key={cobro.id ?? cobro.numero} cobro={cobro} />
                  ))}
                </ul>
              </div>
            ) : (
              <p className="text-sm text-slate-500">
                No hay certificaciones emitidas pendientes de cobro.
              </p>
            )}
          </section>

          <section aria-labelledby="indicadores-panel" className="space-y-3">
            <h2
              id="indicadores-panel"
              className="text-lg font-semibold tracking-tight text-slate-950"
            >
              Indicadores del asiento
            </h2>
            <div className="grid gap-4 lg:grid-cols-3">
              <Bloque titulo="Parte del día">
                <div className="grid grid-cols-2 gap-2">
                  <Dato
                    etiqueta="Tareas de hoy"
                    valor={datos.indicadores.parteDelDia.conteos.tareasHoy}
                  />
                  <Dato
                    etiqueta="Vencidas"
                    valor={
                      datos.indicadores.parteDelDia.conteos.tareasVencidas
                    }
                  />
                  <Dato
                    etiqueta="Cobros pendientes"
                    valor={eur0.format(
                      datos.indicadores.parteDelDia.conteos.importePendiente,
                    )}
                  />
                  <Dato
                    etiqueta="Cotización en juego"
                    valor={eur0.format(
                      datos.indicadores.parteDelDia.conteos.ponderadoEnJuego,
                    )}
                  />
                </div>
                {datos.indicadores.parteDelDia.tareasHoy.length ? (
                  <ul className="space-y-1">
                    {datos.indicadores.parteDelDia.tareasHoy.map((tarea) => (
                      <LineaTarea key={tarea.id ?? tarea.titulo} tarea={tarea} />
                    ))}
                  </ul>
                ) : (
                  <p className="text-slate-500">Nada urgente para hoy.</p>
                )}
              </Bloque>

              <Bloque titulo="Riesgos">
                <div className="grid grid-cols-2 gap-2">
                  <Dato
                    etiqueta="Vencidas"
                    valor={datos.indicadores.riesgos.conteos.tareasVencidas}
                  />
                  <Dato
                    etiqueta="En 7 días"
                    valor={datos.indicadores.riesgos.conteos.tareas7d}
                  />
                  <Dato
                    etiqueta="Cobros >90 d"
                    valor={eur0.format(
                      datos.indicadores.riesgos.conteos.cobrosMayor90,
                    )}
                  />
                  <Dato
                    etiqueta="Trámites atascados"
                    valor={datos.indicadores.riesgos.conteos.tramitesAtascados}
                  />
                  <Dato
                    etiqueta="Obra sin acta"
                    valor={
                      datos.indicadores.riesgos.conteos
                        .expedientesEnObraSinActa30d
                    }
                  />
                  <Dato
                    etiqueta="Carga abierta"
                    valor={datos.indicadores.riesgos.conteos.cargaAbierta}
                  />
                </div>
                {datos.indicadores.riesgos.tramitesAtascados.length ? (
                  <ul>
                    {datos.indicadores.riesgos.tramitesAtascados.map(
                      (tramite) => (
                        <LineaTramite
                          key={tramite.id ?? tramite.tramite}
                          tramite={tramite}
                        />
                      ),
                    )}
                  </ul>
                ) : null}
                {datos.indicadores.riesgos.expedientesEnObraSinActa30d.length ? (
                  <ul>
                    {datos.indicadores.riesgos.expedientesEnObraSinActa30d.map(
                      (expediente) => (
                        <LineaObra
                          key={expediente.id ?? expediente.ref}
                          expediente={expediente}
                        />
                      ),
                    )}
                  </ul>
                ) : null}
              </Bloque>

              <Bloque titulo="Plan semanal">
                <p className="text-xs text-slate-500">
                  {dia(datos.indicadores.planSemanal.desde)} →{" "}
                  {dia(datos.indicadores.planSemanal.hasta)}
                </p>
                <div className="grid grid-cols-2 gap-2">
                  <Dato
                    etiqueta="Tareas en 7 días"
                    valor={datos.indicadores.planSemanal.conteos.tareas7d}
                  />
                  <Dato
                    etiqueta="Vencidas"
                    valor={datos.indicadores.planSemanal.conteos.tareasVencidas}
                  />
                  <Dato
                    etiqueta="Cobros abiertos"
                    valor={
                      datos.indicadores.planSemanal.conteos.cobrosPendientes
                    }
                  />
                  <Dato
                    etiqueta="Trámites"
                    valor={
                      datos.indicadores.planSemanal.conteos.tramitesAtascados
                    }
                  />
                </div>
                {datos.indicadores.planSemanal.tareas7d.length ? (
                  <ul className="space-y-1">
                    {datos.indicadores.planSemanal.tareas7d.map((tarea) => (
                      <LineaTarea key={tarea.id ?? tarea.titulo} tarea={tarea} />
                    ))}
                  </ul>
                ) : (
                  <p className="text-slate-500">Sin vencimientos esta semana.</p>
                )}
              </Bloque>
            </div>
          </section>
        </>
      ) : null}

      {puedeVerEstudio && estudio.data ? (
        <section aria-labelledby="estudio-panel" className="space-y-3">
          <h2
            id="estudio-panel"
            className="text-lg font-semibold tracking-tight text-slate-950"
          >
            Datos del estudio
          </h2>
          <Bloque titulo="Formularios del estudio">
            <p>
              Diagnóstico:{" "}
              <strong>
                {estudio.data.diagnostico.archivo.length} ronda
                {estudio.data.diagnostico.archivo.length === 1 ? "" : "s"}{" "}
                archivada
                {estudio.data.diagnostico.archivo.length === 1 ? "" : "s"}
              </strong>{" "}
              · Formulario 2:{" "}
              <strong>
                {estudio.data.formulario2
                  ? "recibido"
                  : "pendiente de completar"}
              </strong>
            </p>
            <Link
              to="/oficina/datos-estudio"
              className="inline-block rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Ver todo · Formularios del estudio
            </Link>
          </Bloque>
        </section>
      ) : null}
    </div>
  );
}
