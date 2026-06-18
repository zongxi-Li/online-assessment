# 智能出题与测评小程序

> 基于 AI 的智能出题、组卷、考试与学习分析平台

版本：`v1.0.0-rc.1`

## 项目简介

本项目是一个完整的智能出题与测评解决方案，包含：
- **FastAPI 后端**：提供 RESTful API，支持多租户、RBAC 权限、AI 出题与阅卷
- **Vue3 管理后台**：教师/管理员使用的 Web 管理界面
- **微信小程序**：学生端移动应用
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
│       │   ├── practice/    # 练习
│       │   ├── wrong/       # 错题本
│       │   ├── report/      # 学习报告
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

## 演示账号

| 角色 | 用户名 | 密码 | 说明 |
|------|--------|------|------|
| 管理员 | admin | admin123456 | 全部权限 |
| 教师 | teacher | teacher123 | 出题、组卷、阅卷 |
| 学生 | student | student123 | 考试、练习 |

## 核心功能

### 后端 API

| 模块 | 功能 |
|------|------|
| 认证 | 登录、Token 刷新、用户信息 |
| 题库 | 题目 CRUD、版本管理、审核流程、AI 出题 |
| 试卷 | 试卷蓝图、智能组卷、试卷快照 |
| 考试 | 考试创建、发布、答题、交卷、异常监控 |
| 阅卷 | 客观题自动评分、主观题 AI 评分、人工复核 |
| 学习 | 错题本、学习报告、推荐练习 |
| 内容 | 文档上传解析、知识点提取 |
| 系统 | 健康检查、审计日志、AI 任务监控 |

### AI Mock 模式

未配置 API Key 时，系统自动启用 Mock 模式：
- **出题**：根据知识点和题型生成示例题目
- **阅卷**：基于关键词匹配进行主观题评分
- **解析**：生成标准答案解析
- **知识点提取**：从文档中提取示例知识点
- **报告生成**：生成学习报告摘要

配置真实 AI 模型：在 `.env` 中设置 `MODEL_GATEWAY_URL` 和 `MODEL_GATEWAY_TOKEN`。

## 测试

```bash
# 运行后端测试
make test

# 代码检查
make lint
```

测试覆盖：
- 认证与权限（6 个测试）
- 题库管理与审核（6 个测试）
- 考试流程（3 个测试）
- AI 网关 Mock（5 个测试）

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
