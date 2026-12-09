# terralia — base del proyecto

Estructura base lista para empezar a desarrollar `terralia`. El stack replica el
patrón de los proyectos del VPS (FastAPI + PostgreSQL + React/Vite + Nginx +
Caddy), con algunas mejoras de seguridad y operación.

## Stack

- **Backend**: Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL
- **Frontend**: React 19, Vite 8, TypeScript, Tailwind CSS 4, React Router 7,
  TanStack Query, Axios
- **Servidor web**: Nginx (SPA + proxy `/api`)
- **Contenedores**: Docker multi-stage, backend como usuario no root
- **Auth base**: JWT de acceso + refresh token en cookie HttpOnly, bcrypt,
  rate limit en login
- **Calidad**: Ruff, pytest, ESLint, build TypeScript y Playwright (en local con `make check` y `make e2e`)

## Legacy — código original

Terralia se migra desde un código original (OBRA, Node sin dependencias) que
**no forma parte de este repositorio**. Se usó solo como referencia de
fórmulas, prompts y casos límite; el código nuevo no lo ejecuta, no lo importa
ni lo copia. El gate `scripts/gate_no_legacy.sh` (se ejecuta a mano) falla si
el código nuevo referencia una carpeta `legacy/`. Detalles en el plan de
migración (`docs/PLAN_MIGRACION.md`) y en el plan operativo de exportación
paquete a paquete (`docs/PLAN_EXPORTACION_LEGACY.md`).

## Estructura

```txt
repo/
├── docs/
│   ├── PLAN_MIGRACION.md           # Decisiones de arquitectura y doctrina clean-room
│   └── PLAN_EXPORTACION_LEGACY.md  # Plan operativo: paquetes EX-nn por oleada
├── backend/
│   ├── app/
│   │   ├── api/deps.py          # Dependencias de autenticación
│   │   ├── core/                # Seguridad JWT y rate limit
│   │   ├── database/base.py     # Engine, sesión y Base
│   │   ├── models/user.py       # Modelo User
│   │   ├── routers/             # health y auth
│   │   ├── schemas/auth.py      # Schemas Pydantic
│   │   ├── config.py            # Settings por entorno
│   │   └── main.py              # Aplicación FastAPI
│   ├── alembic/                 # Migraciones
│   ├── scripts/seed_admin.py    # Admin inicial idempotente
│   ├── tests/                   # Tests sin dependencia de PostgreSQL
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── api/                 # Cliente Axios con refresh automático
│       ├── components/          # Layout y guards de ruta
│       ├── hooks/useAuth.ts
│       ├── pages/               # Login y Dashboard
│       └── types/
├── docker/                      # Nginx y entrypoint
├── scripts/                     # dev.sh y gate_no_legacy.sh
├── Dockerfile
├── Makefile
├── .env.example
└── README.md
```

## Desarrollo local

Requisitos: Python 3.12, Node 22, npm y acceso a PostgreSQL (o túnel SSH).

```bash
cd /opt/apps/terralia/repo

# 1. Instalar dependencias (crea .venv)
make install

# 2. Revisar el .env del proyecto (un nivel arriba)
#    DEV_DATABASE_URL debe apuntar a la base de desarrollo.

# 3. Aplicar migraciones
make migrate

# 4. Crear el admin inicial
make seed-admin

# 4b. (desarrollo) Crear un usuario por cada rol de plataforma y estudio
make seed-usuarios

# 5. Arrancar backend y frontend con un solo comando
make dev          # http://127.0.0.1:5176 (Ctrl+C detiene ambos)
```

### Usuarios base de desarrollo (`make seed-usuarios`)

El seed es idempotente y crea el asiento `BASE` (`Estudio base`) más una cuenta
por cada rol. Todas comparten la contraseña `secret123` (configurable con
`--password` o `SEED_BASE_PASSWORD`):

| Cuenta | Zona | Rol |
|---|---|---|
| `admin@terralia.com` | plataforma | administrador de plataforma |
| `socio@terralia.com` | estudio | `socio` |
| `estudio@terralia.com` | estudio | `estudio` |
| `gestor@terralia.com` | estudio | `gestor` |
| `tecnico@terralia.com` | estudio | `tecnico` |
| `delineante@terralia.com` | estudio | `delineante` |
| `operador@terralia.com` | estudio | `operator` |

Son credenciales de arranque: cámbialas antes de usar datos reales. El script
se niega a ejecutarse con `APP_ENV=production` salvo que se pase
`--permitir-produccion`.

## Correo saliente

`backend/app/services/correo.py` implementa el envío por SMTP con STARTTLS/SSL,
autenticación opcional, texto + HTML, adjuntos (también inline), plantillas
Jinja2, reintentos y códigos de error estables. Es **opcional**: sin
`SMTP_HOST` ni remitente, responde `503 EMAIL_NO_CONFIGURADO` y el resto de la
aplicación sigue funcionando.

Configura las variables `SMTP_*` de `.env.example` y comprueba el estado con:

```bash
make correo ARGS='--estado'
make correo ARGS='--para cliente@example.com --asunto Prueba --texto "Hola desde Terralia"'
make correo ARGS='--para cliente@example.com --asunto Prueba --plantilla prueba.html --contexto @contexto.json'
```

El target carga el `.env` del proyecto y ejecuta
`python -m scripts.enviar_correo`; también puedes invocarlo a mano exportando
antes las variables del `.env`.

Desde código:

```python
from app.services import correo

correo.enviar(
    "cliente@example.com",
    "Presupuesto disponible",
    texto="Adjuntamos el presupuesto solicitado.",
    html="<p>Adjuntamos el presupuesto solicitado.</p>",
    adjuntos=[correo.Adjunto.desde_fichero("presupuesto.pdf")],
)
```

`make dev` detecta puertos ocupados y arranca en el siguiente libre. Si prefieres
dos terminales:

```bash
make dev-back     # http://127.0.0.1:8000
make dev-front    # http://127.0.0.1:5176
```

Vite proxya `/api` hacia el backend, así que el frontend usa siempre rutas
relativas y no necesita CORS en desarrollo.

## Tests y lint

```bash
make test
make lint
make check
```

Los tests de salud y seguridad no necesitan una base de datos real.

## Docker

Desde `/opt/apps/terralia` (el `docker-compose.yml` vive un nivel por encima del
repo):

```bash
docker compose build
docker compose up -d
docker compose ps
docker compose logs -f app
```

El contenedor aplica `alembic upgrade head` al arrancar, con reintentos si
PostgreSQL aún no está listo.

## Variables de entorno

Ver `.env.example`. Las variables críticas son:

- `DATABASE_URL` — conexión de producción (`postgres-main:5432`)
- `DEV_DATABASE_URL` / `TEST_DATABASE_URL` — conexiones locales
- `SECRET_KEY` — mínimo 32 caracteres en producción
- `COOKIE_SECURE=true` — obligatorio en producción
- `ADMIN_EMAIL` / `ADMIN_PASSWORD` — usadas solo por el seed

El entrypoint rechaza arrancar en producción si detecta placeholders.

## Endpoints base

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/health` | Liveness de la API |
| GET | `/api/health/ready` | Readiness + comprobación de PostgreSQL |
| POST | `/api/auth/login` | Login (rate limit 5/min) |
| POST | `/api/auth/refresh` | Renueva el access token con la cookie |
| POST | `/api/auth/logout` | Borra la cookie de refresh |
| GET | `/api/auth/me` | Usuario autenticado |

La documentación OpenAPI (`/api/docs`) se desactiva automáticamente en
producción. En desarrollo está disponible.

## Convenciones

- `APP_ENV` decide la base de datos: `production`, `development` o `test`.
- Las rutas de API van bajo `/api`.
- Los modelos usan UUID y timestamps con zona horaria.
- Las migraciones se generan con `make migration MSG="descripción"`.
- No commitear `.env`, dumps ni `node_modules`.

## Siguientes pasos

1. Definir dominio real y actualizar `.env` + `Caddyfile.snippet`.
2. Crear base y usuario en PostgreSQL.
3. Levantar con Docker, crear admin y verificar `/api/health/ready`.
4. Añadir los primeros modelos/routers del negocio.
5. Configurar backup del proyecto y monitor en Uptime Kuma.
