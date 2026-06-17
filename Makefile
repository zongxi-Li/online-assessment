.PHONY: help install dev test lint build docker-up docker-down db-migrate db-seed

help:
	@echo "智能出题与测评小程序 - 开发命令"
	@echo ""
	@echo "后端 (FastAPI):"
	@echo "  make install      安装后端依赖"
	@echo "  make dev          启动后端开发服务器"
	@echo "  make test         运行后端测试"
	@echo "  make lint         代码检查"
	@echo "  make db-migrate   运行数据库迁移"
	@echo "  make db-seed      初始化演示数据"
	@echo ""
	@echo "前端 (Vue3 管理后台):"
	@echo "  make admin-install  安装管理后台依赖"
	@echo "  make admin-dev      启动管理后台开发服务器"
	@echo "  make admin-build    构建管理后台"
	@echo ""
	@echo "小程序:"
	@echo "  make mini-install   安装小程序依赖"
	@echo "  make mini-dev       启动小程序开发服务器"
	@echo ""
	@echo "Docker:"
	@echo "  make docker-up     启动所有服务"
	@echo "  make docker-down   停止所有服务"
	@echo "  make build         构建所有镜像"

install:
	cd apps/api && pip install -e ".[dev]"

dev:
	cd apps/api && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

test:
	cd apps/api && pytest -v --tb=short

lint:
	cd apps/api && ruff check app/ tests/ && ruff format --check app/ tests/

build:
	docker compose build

db-migrate:
	cd apps/api && alembic upgrade head

db-seed:
	cd apps/api && python -m app.seed

admin-install:
	cd apps/admin && npm install

admin-dev:
	cd apps/admin && npm run dev

admin-build:
	cd apps/admin && npm run build

mini-install:
	@echo "微信小程序无需 npm install，使用微信开发者工具打开 apps/mp 目录"

mini-dev:
	@echo "请使用微信开发者工具打开 apps/mp 目录进行开发"

docker-up:
	docker compose up -d

docker-down:
	docker compose down
