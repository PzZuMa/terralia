/**
 * Secciones de los formularios públicos (EX-09).
 *
 * Son datos de contrato transcritos de `diagnostico.html` y
 * `formulario2.html`: los campos, obligatoriedad, opciones y ayudas son los
 * mismos que veían las empresas. El servidor no valida campo a campo (el
 * contrato vive aquí); aquí tampoco hay cálculos de negocio.
 */

export type TipoFormulario = "diagnostico" | "formulario2";

export type TipoCampo = "text" | "number" | "select" | "textarea" | "checklist";

export interface CampoFormularioPublico {
  k: string;
  l: string;
  t?: TipoCampo;
  o?: string[];
  items?: string[];
  ph?: string;
  req?: boolean;
}

export interface SeccionFormularioPublico {
  id: string;
  titulo: string;
  descripcion: string;
  preparar?: string;
  tipo?: "checklist";
  items?: string[];
  extras?: CampoFormularioPublico[];
  campos?: CampoFormularioPublico[];
}

export interface DefinicionFormulario {
  tipo: TipoFormulario;
  titulo: string;
  secciones: SeccionFormularioPublico[];
}

export const SECCIONES_DIAGNOSTICO: SeccionFormularioPublico[] = [
  {
    id: "empresa",
    titulo: "1 · Datos de la empresa",
    descripcion: "Quiénes sois y cómo está constituida la empresa.",
    preparar: "Ten a mano el CIF, la escritura o el registro mercantil.",
    campos: [
      { k: "nombre", l: "Nombre / razón social", req: true },
      { k: "cif", l: "CIF / NIF" },
      {
        k: "formaJuridica",
        l: "Forma jurídica",
        t: "select",
        o: ["Autónomo", "S.L.", "S.L.L.", "S.A.", "Comunidad de bienes", "Otra"],
      },
      { k: "fundacion", l: "Año de fundación", t: "number" },
      { k: "direccion", l: "Dirección" },
      { k: "municipio", l: "Municipio" },
      { k: "provincia", l: "Provincia" },
      {
        k: "personas",
        l: "Nº de personas en plantilla (incluye socios)",
        t: "number",
        req: true,
      },
      { k: "socios", l: "Nº de socios", t: "number" },
    ],
  },
  {
    id: "equipo",
    titulo: "2 · Equipo y dedicación",
    descripcion:
      "Composición del equipo por categoría. Aproximado vale: se refinará después.",
    preparar: "Nº de personas por categoría y sueldo bruto anual aproximado.",
    campos: [
      { k: "arquitectos", l: "Arquitectos colegiados (nº)", t: "number" },
      {
        k: "arquitectosTecnicos",
        l: "Arquitectos técnicos / aparejadores (nº)",
        t: "number",
      },
      { k: "ingenieros", l: "Ingenieros (nº)", t: "number" },
      { k: "tecnicos", l: "Técnicos / delineantes (nº)", t: "number" },
      { k: "administracion", l: "Administración / gestión (nº)", t: "number" },
      {
        k: "brutoMedioAnual",
        l: "Sueldo bruto ANUAL medio por persona (€, aproximado)",
        t: "number",
        ph: "30000",
      },
      {
        k: "horasAnuales",
        l: "Horas de dedicación anuales por persona (aproximado)",
        t: "number",
        ph: "1800",
      },
      {
        k: "comentarioEquipo",
        l: "Algo que debamos saber sobre el equipo",
        t: "textarea",
      },
    ],
  },
  {
    id: "actividades",
    titulo: "3 · Actividades que desarrolláis",
    descripcion:
      "Marca TODAS las actividades que realizáis actualmente. Esto determina qué módulos se activarán en la plataforma.",
    preparar: "Lista de servicios que ofrecéis (web, folleto, lo que tengáis).",
    tipo: "checklist",
    items: [
      "Proyectos de obra nueva (redacción completa)",
      "Reformas y rehabilitación",
      "Dirección facultativa de obra",
      "Dirección de ejecución / jefatura de obra",
      "Informes técnicos y periciales",
      "Gestión de licencias y trámites urbanísticos",
      "Planeamiento y gestión urbanística",
      "Interiorismo",
      "Certificaciones energéticas",
      "Levantamientos de planos",
      "Estudios de patologías y dictámenes",
      "Coordinación de seguridad y salud",
      "Estudios geotécnicos",
      "Docencia y formación",
      "Consultoría",
      "Maquetas y renders",
      "Otra (especificar abajo)",
    ],
    extras: [
      {
        k: "actividadPrincipal",
        l: "¿Cuál es vuestra actividad PRINCIPAL (la que más ingresos os da)?",
      },
      {
        k: "actividadOtra",
        l: "Si marcaste «otra», especifícala",
      },
    ],
  },
  {
    id: "clientes",
    titulo: "4 · Clientes",
    descripcion: "A quién le vendéis y cómo es la relación.",
    preparar:
      "Nº aproximado de clientes activos y % de facturación que viene de recurrentes.",
    campos: [
      {
        k: "tiposCliente",
        l: "Tipos de cliente (marca todos)",
        t: "checklist",
        items: [
          "Particulares (vivienda)",
          "Promotoras",
          "Administraciones públicas",
          "Otros estudios (subcontrata)",
          "Empresas (oficinas, local)",
          "Comunidades de propietarios",
          "Seguros (periciales)",
        ],
      },
      {
        k: "clientesActivos",
        l: "Nº de clientes activos ahora mismo",
        t: "number",
      },
      {
        k: "clientesAnuales",
        l: "Nº de clientes nuevos al año (aproximado)",
        t: "number",
      },
      {
        k: "recurrentes",
        l: "¿Qué % de ingresos viene de clientes recurrentes?",
        t: "select",
        o: ["< 25%", "25–50%", "50–75%", "> 75%", "No lo sé"],
      },
      {
        k: "formaCobro",
        l: "¿Cómo cobráis habitualmente?",
        t: "select",
        o: [
          "Por proyecto (precio cerrado)",
          "Por horas",
          "Por % del presupuesto de obra",
          "Mensualidad / retained",
          "Mixto",
        ],
      },
      {
        k: "problemaClientes",
        l: "¿Cuál es vuestro mayor problema con los clientes?",
        t: "textarea",
      },
    ],
  },
  {
    id: "herramientas",
    titulo: "5 · Herramientas actuales",
    descripcion: "Qué software usáis ahora y qué os funciona o falta.",
    preparar:
      "Lista de programas que usáis a diario (incluido Excel si es vuestra herramienta principal).",
    campos: [
      {
        k: "cad",
        l: "Software de dibujo / CAD / BIM",
        ph: "AutoCAD, Revit, ArchiCAD, FreeCAD...",
      },
      {
        k: "presupuesto",
        l: "Software de mediciones y presupuesto",
        ph: "Presto, Menfis, Excel...",
      },
      {
        k: "gestion",
        l: "Software de gestión (clientes, proyectos)",
        ph: "Excel, Odoo, ninguno...",
      },
      {
        k: "facturacion",
        l: "Software de facturación",
        ph: "Facturae, Holded, gestoría...",
      },
      {
        k: "normativa",
        l: "¿Cómo consultáis la normativa?",
        t: "select",
        o: [
          "BOE / web oficial",
          "Base de datos de pago",
          "Manual en papel",
          "Pregunto a un colega",
          "No la consulto habitualmente",
        ],
      },
      {
        k: "queFalta",
        l: "¿Qué herramienta os falta que más os haría falta?",
        t: "textarea",
      },
    ],
  },
  {
    id: "gestion",
    titulo: "6 · Aspectos de gestión",
    descripcion: "Cómo gestionáis los proyectos y el día a día.",
    preparar: "Nº de proyectos que lleváis a la vez ahora mismo.",
    campos: [
      {
        k: "proyectosSimultaneos",
        l: "Nº de proyectos simultáneos (aproximado)",
        t: "number",
      },
      {
        k: "presupuestoAnual",
        l: "¿Elaboráis presupuesto anual del estudio?",
        t: "select",
        o: ["Sí, cada año", "A veces", "Nunca", "No sé cómo se hace"],
      },
      {
        k: "controlHoras",
        l: "¿Controláis las horas dedicadas a cada proyecto?",
        t: "select",
        o: ["Sí, con herramienta", "Sí, a mano / Excel", "Aproximadamente", "No"],
      },
      {
        k: "calidad",
        l: "¿Tenéis protocolo o sistema de calidad?",
        t: "select",
        o: ["ISO 9001", "Protocolo propio", "Revisión informal", "Ninguno"],
      },
      {
        k: "coordinacion",
        l: "¿Cómo detectáis choques/incoherencias entre disciplinas?",
        t: "select",
        o: [
          "Reunión de equipo",
          "Revisión manual del plano",
          "Software BIM",
          "Cuando aparece el problema en obra",
        ],
      },
      {
        k: "seguimientoObra",
        l: "¿Cómo lleváis el seguimiento de obra en marcha?",
        t: "select",
        o: ["Libreta / anotaciones", "Excel", "Actas formales", "App específica"],
      },
      {
        k: "documentacion",
        l: "¿Cómo gestionáis la documentación de proyecto (planos, memoria, cálculo)?",
        t: "select",
        o: [
          "Carpetas en mi ordenador",
          "Nube compartida",
          "Gestor documental",
          "Lo mezcla cada uno",
        ],
      },
    ],
  },
  {
    id: "contabilidad",
    titulo: "7 · Contabilidad y tesorería",
    descripcion:
      "Situación económica del estudio. Todo es aproximado y confidencial.",
    preparar:
      "Facturación del último año, gasto fijo mensual, cómo gestionáis el IVA.",
    campos: [
      {
        k: "quienContabilidad",
        l: "¿Quién lleva la contabilidad?",
        t: "select",
        o: [
          "Gestoría externa",
          "Persona interna dedicada",
          "Yo mismo / socio",
          "Estamos regularizando",
        ],
      },
      {
        k: "facturacionAnual",
        l: "Facturación anual aproximada (€)",
        t: "number",
        ph: "150000",
      },
      {
        k: "gastoMensual",
        l: "Gasto fijo mensual aproximado (alquiler + sueldos + servicios)",
        t: "number",
        ph: "8000",
      },
      {
        k: "flujoCaja",
        l: "¿Tenéis problemas de flujo de caja?",
        t: "select",
        o: [
          "Nunca",
          "A veces (cobramos tarde)",
          "Frecuentemente",
          "Es nuestro mayor problema",
        ],
      },
      {
        k: "iva",
        l: "¿Cómo gestionáis el IVA de las facturas?",
        t: "select",
        o: [
          "Lo aparto cada trimestre",
          "Me pillan los trimestres",
          "Lo lleva la gestoría",
          "No estoy seguro",
        ],
      },
      {
        k: "herramientaFacturar",
        l: "¿Qué usáis para emitir facturas?",
        ph: "Facturae, Holded, plantilla Word...",
      },
    ],
  },
  {
    id: "honorarios",
    titulo: "8 · Honorarios",
    descripcion:
      "Cómo calculáis lo que cobráis. Sin que sea una tarifa: es para saber vuestro método.",
    preparar:
      "Cómo calculáis el precio de un encargo tipo (aunque sea a ojo: describirlo).",
    campos: [
      {
        k: "metodoHonorarios",
        l: "¿Cómo calculáis los honorarios?",
        t: "select",
        o: [
          "Por horas: horas estimadas × coste/hora",
          "Por m² de superficie construida",
          "Por % del presupuesto de ejecución de obra",
          "Precio cerrado a ojo (experiencia)",
          "Siguiendo un baremo profesional",
          "Lo que el cliente acepta pagar",
          "No tengo método claro",
        ],
      },
      {
        k: "usoBaremo",
        l: "Si usáis baremo, ¿cuál?",
        ph: "Colegio, propio...",
      },
      {
        k: "porcentajeImprevistos",
        l: "¿Qué margen añadís para imprevistos (% sobre coste)?",
        t: "number",
        ph: "20",
      },
      {
        k: "revisionPrecios",
        l: "¿Cuándo fue la última vez que revisasteis vuestros precios?",
        t: "select",
        o: ["Este año", "Hace 2-3 años", "Hace más de 5 años", "Nunca"],
      },
      {
        k: "satisfaccionHonorarios",
        l: "¿Estáis satisfechos con lo que cobráis?",
        t: "select",
        o: [
          "Sí",
          "A veces me quedo corto",
          "Frecuentemente me quedo corto",
          "No, cobro poco",
        ],
      },
      {
        k: "comentarioFinal",
        l: "Cualquier cosa que quieras añadir sobre tu situación o necesidades",
        t: "textarea",
      },
    ],
  },
];

export const SECCIONES_FORMULARIO2: SeccionFormularioPublico[] = [
  {
    id: "estudio",
    titulo: "1 · Contacto y datos oficiales del estudio",
    descripcion:
      "Lo que faltó en el primer formulario y usan los documentos y certificaciones.",
    preparar:
      "Teléfono y email del estudio, nº de colegiado del titular, póliza de RC y IBAN (facturación).",
    campos: [
      { k: "telefono", l: "Teléfono del estudio" },
      { k: "email", l: "Email del estudio" },
      { k: "colegio", l: "Colegio profesional (provincia)" },
      { k: "colegiado", l: "Nº de colegiado del titular" },
      {
        k: "polizaRc",
        l: "Póliza de responsabilidad civil (nº y vencimiento)",
      },
      { k: "iban", l: "IBAN de facturación" },
      {
        k: "contactoPreferido",
        l: "Vía de contacto preferida",
        t: "select",
        o: ["Teléfono", "Email", "WhatsApp"],
      },
    ],
  },
  {
    id: "socios",
    titulo: "2 · Socios: horas y retribución objetivo",
    descripcion:
      "El primer formulario dejó a los socios sin nómina ni horas. Sin esto, el plan económico no puede fijar el honorario mínimo real.",
    preparar:
      "Horas anuales reales de dedicación de cada socio y la retribución que NECESITAIS sacar cada uno (no la que sale si sobra).",
    campos: [
      {
        k: "horasSocio1",
        l: "Socio 1 (arquitecto) — horas/año reales",
        t: "number",
      },
      { k: "horasSocio2", l: "Socio 2 (arquitecto técnico) — horas/año", t: "number" },
      { k: "horasSocio3", l: "Socio 3 (ingeniero) — horas/año", t: "number" },
      {
        k: "retribucionObjetivo",
        l: "Retribución objetivo por socio (€/año, la que necesitáis)",
        t: "number",
        req: true,
      },
      {
        k: "comentarioSocios",
        l: "Reparto de trabajos y dedicaciones distintas (si las hay)",
        t: "textarea",
      },
    ],
  },
  {
    id: "gastos",
    titulo: "3 · Desglose del gasto mensual (≈ 7.500 €)",
    descripcion:
      "El primer formulario dio el total (7.500 €/mes). Para actuar hay que saber dónde está.",
    preparar:
      "Últimas facturas o el Excel de gastos: alquiler, software, seguros, desplazamientos…",
    campos: [
      { k: "alquiler", l: "Alquiler / local (€/mes)", t: "number" },
      {
        k: "software",
        l: "Software: AutoCAD, Revit, Presto, Arquímedes… (€/mes en total)",
        t: "number",
      },
      {
        k: "segurosColegiaciones",
        l: "Seguros y colegiaciones (€/mes)",
        t: "number",
      },
      {
        k: "servicios",
        l: "Luz, agua, teléfono, internet (€/mes)",
        t: "number",
      },
      {
        k: "desplazamientos",
        l: "Desplazamientos y dietas (€/mes)",
        t: "number",
      },
      {
        k: "colaboradores",
        l: "Colaboradores externos medios (€/mes)",
        t: "number",
      },
      { k: "otrosGastos", l: "Otros gastos (€/mes)", t: "number" },
      { k: "notaGastos", l: "Aclaraciones sobre el gasto", t: "textarea" },
    ],
  },
  {
    id: "clientes",
    titulo: "4 · Cartera de clientes (declarasteis 30 activos)",
    descripcion:
      "Cuántos por tipo y quiénes son los mayores. Nombres o iniciales: para dimensionar el riesgo de concentración.",
    preparar:
      "Lista mental de los 5 clientes que más os facturan y el reparto por tipo.",
    campos: [
      { k: "nParticulares", l: "Particulares (vivienda) — nº", t: "number" },
      { k: "nPromotoras", l: "Promotoras — nº", t: "number" },
      { k: "nAapp", l: "Administraciones públicas — nº", t: "number" },
      { k: "nEstudios", l: "Otros estudios (subcontrata) — nº", t: "number" },
      {
        k: "nComunidades",
        l: "Comunidades de propietarios — nº",
        t: "number",
      },
      {
        k: "cincoMayores",
        l: "Los 5 que más facturan (nombre o iniciales + €/año aprox.)",
        t: "textarea",
      },
      {
        k: "antiguedadCobro",
        l: "Antigüedad media de cobro",
        t: "select",
        o: ["Menos de 30 días", "30–60 días", "60–90 días", "Más de 90 días"],
      },
      {
        k: "impagosAnuales",
        l: "€ dejados de cobrar al año (aprox.)",
        t: "number",
      },
    ],
  },
  {
    id: "expedientes",
    titulo: "5 · Los 30 expedientes en curso",
    descripcion:
      "El primer formulario declaró 30 proyectos simultáneos. Para saber si sostienen el negocio hace falta el detalle.",
    preparar:
      "Bombead de vuestro Excel o Presto: nº por estado y honorarios medios por tipo.",
    campos: [
      {
        k: "nTramitacion",
        l: "En tramitación (proyecto/licencia) — nº",
        t: "number",
      },
      { k: "nObra", l: "En obra (direcciones) — nº", t: "number" },
      {
        k: "nTerminado",
        l: "Terminados pendientes de cobro — nº",
        t: "number",
      },
      {
        k: "honorarioObraNueva",
        l: "Honorario medio obra nueva (€)",
        t: "number",
      },
      { k: "honorarioReforma", l: "Honorario medio reforma (€)", t: "number" },
      {
        k: "honorarioDE",
        l: "Honorario medio dirección de ejecución (€)",
        t: "number",
      },
      {
        k: "pendienteCobro",
        l: "Total pendiente de cobro de todos los expedientes (€)",
        t: "number",
        req: true,
      },
      {
        k: "notaExpedientes",
        l: "Aclaraciones (concursos, obras paralizadas…)",
        t: "textarea",
      },
    ],
  },
  {
    id: "encargos",
    titulo: "6 · Encargos y concursos en juego",
    descripcion:
      "Mencionasteis concursos públicos y ofertas rechazadas por precio: cuantifiquémoslo.",
    preparar:
      "Propuestas y concursos vivos: nº, importe y sensación de probabilidad.",
    campos: [
      {
        k: "enJuego",
        l: "Propuestas/concursos vivos ahora — nº",
        t: "number",
      },
      {
        k: "importeMedio",
        l: "Importe medio de lo que perseguís (€)",
        t: "number",
      },
      {
        k: "probabilidad",
        l: "Probabilidad media de ganar (%)",
        t: "number",
      },
      {
        k: "rechazadasAnio",
        l: "Ofertas rechazadas por precio en el último año — nº",
        t: "number",
      },
      {
        k: "cuantoFaltaba",
        l: "En las rechazadas: % de baja que os pidieron aprox.",
        t: "number",
      },
      {
        k: "notaEncargos",
        l: "Detalle si quieres (quién convoca, tipos…)",
        t: "textarea",
      },
    ],
  },
  {
    id: "precios",
    titulo: "7 · Precios y decisiones",
    descripcion: "Las preguntas incómodas que cierran el plan de honorarios.",
    preparar:
      "Sin redondear: qué creéis que vale vuestra hora y qué estaríais dispuestos a cambiar.",
    campos: [
      {
        k: "valorHora",
        l: "¿Cuánto creéis que VALE vuestra hora de trabajo? (€/h)",
        t: "number",
        req: true,
      },
      {
        k: "cobraHora",
        l: "¿Cuánto creéis que COBRÁIS de verdad por hora? (€/h)",
        t: "number",
        req: true,
      },
      {
        k: "imprevistosDispuesto",
        l: "% de imprevistos que incluiríais en ofertas",
        t: "number",
      },
      {
        k: "revisionDispuesto",
        l: "¿Incluiríais revisión de precios en contratos?",
        t: "select",
        o: ["Sí", "Solo en obras largas", "No"],
      },
      {
        k: "recortarEstructura",
        l: "Si hubiera que recortar 2.000 €/mes de estructura, ¿por dónde?",
        t: "textarea",
      },
      {
        k: "horasExtra",
        l: "Horas/mes facturables extra disponibles (realistas)",
        t: "number",
      },
    ],
  },
  {
    id: "actividad",
    titulo: "8 · Dónde va el tiempo",
    descripcion:
      "Distribución aproximada de la actividad: para saber qué produce y qué solo consume.",
    preparar: "Pensad el último trimestre: ¿en qué se os fue el tiempo?",
    campos: [
      {
        k: "pObraNueva",
        l: "% de tiempo en proyectos de obra nueva",
        t: "number",
      },
      {
        k: "pDE",
        l: "% en direcciones de ejecución / obra",
        t: "number",
      },
      {
        k: "pReformas",
        l: "% en reformas y proyectos menores",
        t: "number",
      },
      { k: "pPericiales", l: "% en informes y periciales", t: "number" },
      { k: "pLicencias", l: "% en gestiones de licencias", t: "number" },
      {
        k: "pOtros",
        l: "% en administración, concursos y otros",
        t: "number",
      },
      {
        k: "horasDelineante",
        l: "Horas reales/año del delineante (declarasteis 1.800)",
        t: "number",
      },
      {
        k: "comentarioFinal",
        l: "Lo que quieras añadir y no te hemos preguntado",
        t: "textarea",
      },
    ],
  },
];

export const FORMULARIOS: Record<TipoFormulario, DefinicionFormulario> = {
  diagnostico: {
    tipo: "diagnostico",
    titulo: "Diagnóstico de empresa",
    secciones: SECCIONES_DIAGNOSTICO,
  },
  formulario2: {
    tipo: "formulario2",
    titulo: "Formulario 2",
    secciones: SECCIONES_FORMULARIO2,
  },
};
