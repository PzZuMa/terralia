import logging

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.config import settings
from app.core.audit_middleware import AuditoriaMiddleware
from app.core.errores import ErrorApi, manejar_error_api
from app.core.gate_borrados import (
    ErrorGateHumano,
    exigir_confirmacion_borrado,
    manejar_error_gate,
)
from app.core.rate_limit import limiter
from app.core.uso_agentes_middleware import UsoAgentesMiddleware
from app.routers import (
    acta_evaluacion,
    agentes,
    asientos,
    auditoria,
    auth,
    backlog,
    bc3,
    bcf,
    busqueda,
    cad,
    calendario,
    chat,
    diario,
    economia,
    estudio,
    evidencias,
    exportacion,
    formularios,
    freecad,
    geo,
    health,
    horas,
    ia,
    ifc,
    oficina,
    organizacion,
    panel,
    paquete,
    pdf,
    planos,
    plataforma,
    proyectos,
    urbalex,
)

logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
# El cliente HTTP registra la URL de cada petición a nivel INFO. La base de
# xAI/Grok (y el túnel de UrbaLex) es interna y no debe acabar en los logs.
for _cliente_http in ("httpx", "httpx2", "httpcore"):
    logging.getLogger(_cliente_http).setLevel(logging.WARNING)
del _cliente_http

_is_production = settings.APP_ENV == "production"

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    docs_url=None if _is_production else "/api/docs",
    redoc_url=None,
    openapi_url=None if _is_production else "/api/openapi.json",
    # GD6: el gate humano es una dependencia de la app, no de cada router.
    dependencies=[Depends(exigir_confirmacion_borrado)],
)

app.add_exception_handler(ErrorGateHumano, manejar_error_gate)
app.add_exception_handler(ErrorApi, manejar_error_api)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# El último middleware añadido queda más afuera; CORS envuelve a auditoría para
# que incluso el 500 fail-closed lleve las cabeceras de origen.
app.add_middleware(AuditoriaMiddleware)
app.add_middleware(UsoAgentesMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(asientos.router)
app.include_router(auditoria.router)
app.include_router(oficina.router)
app.include_router(horas.router)
app.include_router(diario.router)
app.include_router(acta_evaluacion.router)
app.include_router(busqueda.router)
app.include_router(backlog.router)
app.include_router(calendario.router)
app.include_router(panel.router)
app.include_router(economia.router)
app.include_router(estudio.router)
app.include_router(formularios.router)
app.include_router(proyectos.router)
app.include_router(planos.router)
app.include_router(cad.router)
app.include_router(freecad.router)
app.include_router(ifc.router)
app.include_router(bcf.router)
app.include_router(bc3.router)
app.include_router(exportacion.router)
app.include_router(paquete.router)
app.include_router(pdf.router)
app.include_router(chat.router)
app.include_router(ia.router)
app.include_router(urbalex.router)
app.include_router(urbalex.enlaces_router)
app.include_router(evidencias.router)
app.include_router(geo.router)
app.include_router(organizacion.router)
app.include_router(agentes.router)
app.include_router(plataforma.router)


@app.get("/api", include_in_schema=False)
def api_root() -> dict[str, str]:
    return {"app": settings.APP_NAME, "version": settings.APP_VERSION}
