SHELL := /bin/bash

VENV_DIR := $(shell pwd)/.venv
PYTHON := $(VENV_DIR)/bin/python
UVICORN := $(VENV_DIR)/bin/uvicorn
ALEMBIC := $(VENV_DIR)/bin/alembic
PYTEST := $(VENV_DIR)/bin/pytest
RUFF := $(VENV_DIR)/bin/ruff

DEV_BACK_HOST ?= 127.0.0.1
DEV_BACK_PORT ?= 8000
DEV_FRONT_HOST ?= 127.0.0.1
DEV_FRONT_PORT ?= 5176
DEV_API_TARGET ?= http://$(DEV_BACK_HOST):$(DEV_BACK_PORT)

.PHONY: help venv install dev dev-back dev-front dev-info migrate migration test e2e lint format seed-admin seed-usuarios correo check gate-datos docker-build docker-up docker-logs docker-down

help:
	@echo "Comandos disponibles:"
	@echo "  make dev              → Arranca backend + frontend en paralelo (Ctrl+C detiene ambos)"
	@echo "  make install          → Crea .venv e instala dependencias Python y Node"
	@echo "  make dev-back         → FastAPI local en :$(DEV_BACK_PORT) (APP_ENV=development)"
	@echo "  make dev-front        → Vite local en :$(DEV_FRONT_PORT)"
	@echo "  make dev-info         → Muestra la configuración local efectiva"
	@echo "  make migrate          → Aplica migraciones en la base de desarrollo"
	@echo "  make migration MSG=x  → Genera una revisión Alembic autogenerada"
	@echo "  make test             → Ejecuta los tests del backend"
	@echo "  make e2e              → Playwright contra backend de test (login, CRUD, borrado)"
	@echo "  make lint             → Ruff + ESLint"
	@echo "  make format           → Formatea el backend con Ruff"
	@echo "  make seed-admin       → Crea o actualiza el administrador inicial"
	@echo "  make seed-usuarios    → Crea los usuarios base de plataforma y estudio"
	@echo "  make correo ARGS=x    → Prueba el correo saliente (p. ej. ARGS='--estado')"
	@echo "  make check            → lint + test"
	@echo "  make gate-datos       → Gate de higiene «sin datos del estudio» + autotest"
	@echo "  make docker-build     → Construye las imágenes del proyecto"
	@echo "  make docker-up        → Levanta el stack"
	@echo "  make docker-logs      → Logs en tiempo real"
	@echo "  make docker-down      → Para el stack (sin borrar datos)"

dev:
	@exec ./scripts/dev.sh

venv:
	python3 -m venv $(VENV_DIR)
	$(PYTHON) -m pip install --upgrade pip

install: venv
	$(PYTHON) -m pip install -r backend/requirements.txt
	cd frontend && npm install

dev-back:
	cd backend && set -a && . ../../.env && set +a && APP_ENV=development $(UVICORN) app.main:app --host $(DEV_BACK_HOST) --port $(DEV_BACK_PORT) --reload

dev-front:
	cd frontend && VITE_API_PROXY_TARGET=$(DEV_API_TARGET) npm run dev -- --host $(DEV_FRONT_HOST) --port $(DEV_FRONT_PORT)

dev-info:
	@echo "APP_ENV=development"
	@echo "DEV_BACK_HOST=$(DEV_BACK_HOST)"
	@echo "DEV_BACK_PORT=$(DEV_BACK_PORT)"
	@echo "DEV_FRONT_HOST=$(DEV_FRONT_HOST)"
	@echo "DEV_FRONT_PORT=$(DEV_FRONT_PORT)"
	@echo "DEV_API_TARGET=$(DEV_API_TARGET)"

migrate:
	cd backend && set -a && . ../../.env && set +a && APP_ENV=development $(ALEMBIC) upgrade head

migration:
	cd backend && set -a && . ../../.env && set +a && APP_ENV=development $(ALEMBIC) revision --autogenerate -m "$(MSG)"

test:
	cd backend && APP_ENV=test $(PYTEST) tests/ -v

e2e:
	cd frontend && npm run test:e2e

lint:
	cd backend && $(RUFF) check app tests scripts
	cd frontend && npm run lint

format:
	cd backend && $(RUFF) format app tests scripts

seed-admin:
	cd backend && set -a && . ../../.env && set +a && APP_ENV=development $(PYTHON) -m scripts.seed_admin

seed-usuarios:
	cd backend && set -a && . ../../.env && set +a && APP_ENV=development $(PYTHON) -m scripts.seed_usuarios $(ARGS)

correo:
	cd backend && set -a && . ../../.env && set +a && APP_ENV=development $(PYTHON) -m scripts.enviar_correo $(ARGS)

check: lint test

gate-datos:
	bash scripts/gate_sin_datos_estudio.sh --self-test

docker-build:
	cd .. && docker compose build

docker-up:
	cd .. && docker compose up -d

docker-logs:
	cd .. && docker compose logs -f

docker-down:
	cd .. && docker compose down
