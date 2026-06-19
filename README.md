# 生产培训资料智能出题与考试管理系统

> 面向生产车间的培训资料解析、AI 出题、考试下发、自动判题与成绩统计平台

版本：`v1.0.0-rc.1`

## 项目简介

本项目围绕“上传培训资料 → AI 生成资料内试题 → 审核发布 → 定向下发 → 工人答题 → 自动判题和统计导出”构建，包含：
- **FastAPI 后端**：提供 RESTful API、三角色权限、车间数据范围、资料解析和考试闭环
- **Vue3 管理后台**：系统管理员和车间负责人共用，根据角色显示不同数据与操作
- **微信小程序**：工人答题端，只保留考试相关功能
- **基础设施**：PostgreSQL + Redis + MinIO + Celery

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端 | FastAPI + SQLAlchemy + Alembic + Pydantic |
| 异步任务 | Celery + Redis |
| 数据库 | PostgreSQL（含 pgvector）|
| 缓存 | Redis |
| 对象存储 | MinIO |
| 管理后台 | Vue3 + Vite + Element Plus + Pinia |
| 小程序 | 微信原生小程序 |
| AI 网关 | 统一适配层，支持 Mock 模式 |
| 容器化 | Docker + Docker Compose |

## 项目结构

```
question glm5.2/
├── apps/
│   ├── api/                 # FastAPI 后端
│   │   ├── app/
│   │   │   ├── ai/          # AI 模型网关
│   │   │   ├── api/         # 路由层
│   │   │   ├── core/        # 核心模块（安全、依赖）
│   │   │   ├── models/      # 数据模型
│   │   │   ├── schemas/     # Pydantic Schema
│   │   │   ├── services/    # 业务逻辑层
│   │   │   ├── worker/      # Celery 任务
│   │   │   ├── config.py    # 配置
│   │   │   ├── database.py  # 数据库连接
│   │   │   ├── main.py      # 应用入口
│   │   │   └── seed.py      # 数据初始化
│   │   ├── alembic/         # 数据库迁移
│   │   ├── tests/           # 测试套件
│   │   └── pyproject.toml
│   ├── admin/               # Vue3 管理后台
│   │   ├── src/
│   │   │   ├── api/         # API 请求
│   │   │   ├── assets/      # 静态资源
│   │   │   ├── layouts/     # 布局组件
│   │   │   ├── router/      # 路由
│   │   │   ├── stores/      # Pinia 状态管理
│   │   │   ├── views/       # 页面
│   │   │   ├── App.vue
│   │   │   └── main.js
│   │   ├── index.html
│   │   ├── vite.config.js
│   │   └── package.json
│   └── mp/                  # 微信小程序
│       ├── pages/
│       │   ├── home/        # 首页
│       │   ├── exam/        # 考试
│       │   ├── report/      # 考试结果
│       │   ├── profile/     # 个人中心
│       │   └── login/       # 登录
│       ├── utils/
│       ├── app.js
│       ├── app.json
│       └── app.wxss
├── infra/
│   ├── docker/              # Dockerfile
│   └── nginx/               # Nginx 配置
├── .env.example             # 环境变量示例
├── docker-compose.yml       # 容器编排
├── Makefile                 # 自动化命令
├── VERSION                  # 版本号
└── CHANGELOG.md             # 变更日志
```

## 快速开始

### 环境要求

- Python 3.11+
- Node.js 18+
- PostgreSQL 15+（或使用 Docker）
- Redis 7+（或使用 Docker）

### 1. 克隆项目

```bash
git clone <repo-url>
cd "question glm5.2"
```

### 2. 后端启动

```bash
# 安装依赖
make install

# 复制环境变量
cp .env.example .env

# 启动 PostgreSQL 和 Redis（推荐使用 Docker）
docker compose up -d postgres redis

# 运行数据库迁移
make db-migrate

# 初始化演示数据
make db-seed

# 启动开发服务器
make dev
```

后端将在 `http://localhost:8000` 启动，API 文档访问 `http://localhost:8000/docs`。

### 3. 管理后台启动

```bash
# 安装依赖
make admin-install

# 启动开发服务器
make admin-dev
```

管理后台将在 `http://localhost:5173` 启动。

### 4. 微信小程序

1. 打开微信开发者工具
2. 导入项目，选择 `apps/mp` 目录
3. AppID 填写测试号或使用 `wxmockappid000000000`
4. 修改 `apps/mp/app.js` 中的 `baseUrl` 指向后端地址

### 5. Docker 一键启动

```bash
# 启动所有服务
make docker-up

# 停止所有服务
make docker-down
```

## 初始账号与角色

| 角色 | 用户名 | 密码 | 说明 |
|------|--------|------|------|
| 系统管理员 `ADMIN` | admin | admin123456 | 管理端全局权限，首次登录后应修改密码 |

管理员在“组织人员”中创建车间负责人和工人账号。车间负责人使用 Web 管理端，工人使用微信小程序。由旧版本迁移得到但尚未关联车间的账号，需要先由管理员补齐车间、班组和岗位归属。

### 初始化测试数据

Docker 服务启动后执行：

```bash
docker compose exec -T api python -m app.demo_seed
```

该命令可重复执行，会创建演示车间、班组、岗位、培训资料、六题型试卷、待考试任务和一份满分历史成绩。

| 用途 | 用户名 | 密码 |
|------|--------|------|
| 车间负责人 | demo_manager | demo123456 |
| 待考试工人 | demo_worker01 | demo123456 |
| 已有成绩工人 | demo_worker02 | demo123456 |

## 核心功能

### 后端 API

| 模块 | 功能 |
|------|------|
| 认证 | 登录、Token 刷新、用户信息 |
| 组织人员 | 车间、班组、岗位、负责人和工人管理，车间级数据隔离 |
| 培训资料 | PDF、Word、Excel、图片和 TXT 上传、解析及来源分块 |
| AI 出题 | 基于选定资料生成结构化题目、答案、解析和来源依据 |
| 题库与试卷 | 题目编辑、单题/题型/整卷重生成、试卷版本和发布快照 |
| 考试任务 | 按车间、班组、岗位或工人定向下发，暂存、幂等交卷和超时处理 |
| 自动判题 | 单选、多选、判断、填空和排序题后端判分 |
| 成绩统计 | 考试汇总、人员明细、题目正确率和 Excel 导出 |
| 系统 | 健康检查、审计日志、AI 任务监控 |

### AI Mock 模式

未配置 API Key 时，系统自动启用 Mock 模式用于开发测试。正式出题必须选择已解析资料，生成结果会校验题型、答案、数量、总分和来源依据。第一版只承诺客观题自动判分。

配置真实 AI 模型：在 `.env` 中设置 `MODEL_GATEWAY_URL` 和 `MODEL_GATEWAY_TOKEN`。

## 测试

```bash
# 运行后端测试
make test

# 代码检查
make lint
```

当前测试覆盖认证与权限、车间数据范围、资料出题、试卷快照、定向考试、重复提交、客观题判分和 Excel 导出。

## 构建

```bash
# 构建管理后台
make admin-build

# 构建 Docker 镜像
make build
```

## API 文档

启动后端后访问：
- Swagger UI：`http://localhost:8000/docs`
- ReDoc：`http://localhost:8000/redoc`

## 架构说明

```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│  微信小程序  │    │  Vue3 管理后台 │    │   外部客户端  │
└──────┬──────┘    └──────┬──────┘    └──────┬──────┘
       │                  │                  │
       └──────────┬───────┴──────────────────┘
                  │
           ┌──────▼──────┐
           │    Nginx    │
           └──────┬──────┘
                  │
           ┌──────▼──────┐
           │   FastAPI   │
           └──────┬──────┘
                  │
    ┌─────────────┼─────────────┐
    │             │             │
┌───▼───┐   ┌────▼────┐   ┌───▼───┐
│PostgreSQL│  │  Redis  │  │ MinIO │
└───────┘   └────┬────┘   └───────┘
                 │
           ┌────▼────┐
           │  Celery │
           └────┬────┘
                │
           ┌────▼────┐
           │ AI 网关  │
           └─────────┘
```

## 开发命令

| 命令 | 说明 |
|------|------|
| `make install` | 安装后端依赖 |
| `make dev` | 启动后端开发服务器 |
| `make test` | 运行测试 |
| `make lint` | 代码检查 |
| `make db-migrate` | 数据库迁移 |
| `make db-seed` | 初始化数据 |
| `make admin-install` | 安装前端依赖 |
| `make admin-dev` | 启动前端开发服务器 |
| `make admin-build` | 构建前端 |
| `make docker-up` | 启动所有 Docker 服务 |
| `make docker-down` | 停止所有 Docker 服务 |
| `make build` | 构建 Docker 镜像 |

## 版本

当前版本：`v1.0.0-rc.1`

详见 [VERSION](VERSION) 和 [CHANGELOG.md](CHANGELOG.md)。

## 许可证

私有项目，版权所有。
