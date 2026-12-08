# Superset 6.1.0 + PolarDB-X 部署手册（独立数据挂载版）

## 1. 目标与范围

本部署包保留现有 Superset 6.1.0 + PolarDB-X 方案：

- Superset 固定为 6.1.0(apache/superset  6.1.0)；
- Docker Compose 运行 Web、初始化、Celery Worker、Beat；
- PostgreSQL 作为 Superset 元数据库；
- Redis 用于缓存和 Celery；
- 业务数据源通过 `mysql+pymysql://` 连接 PolarDB-X；
- 保留 Embedded Dashboard / HS256 Guest Token 约定；
- 不修改前端 Vue/TypeScript 和后端 Java 业务代码。

本方案将依赖清单和 Python 配置复制进自定义镜像。Superset 6.1.0 官方镜像已经包含 `docker-bootstrap.sh` 和 `docker-init.sh`，因此 Compose 不再挂载整个 `./docker` 目录。宿主机只挂载需要持久化的数据目录。

> Apache Superset 官方说明其 Compose 示例并非完整生产高可用方案。本方案是单机自定义 Compose 模板，正式公网生产仍需配置 TLS 反向代理、网络访问控制、备份、监控和恢复演练。

## 2. 目录结构

将部署包解压到 `/data/dockerData/superset`：

```text
/data/dockerData/superset/
├── deploy/
│   ├── docker-compose.yml
│   ├── Dockerfile.superset
│   ├── requirements-local.txt
│   ├── .env.example
│   └── .env
├── config/
│   ├── superset_config.py
│   └── superset_config_docker.py
├── data/
│   ├── superset_home/
│   ├── postgres/
│   └── redis/
├── logs/
├── backup/
│   ├── database/
│   └── config/
└── README.txt
```

`config/superset_config.py` 是 Apache Superset 6.1.0 官方 Docker 基础配置；`superset_config_docker.py` 是自定义覆盖配置。两者均复制进镜像 `/app/pythonpath`。

## 3. Volume 挂载设计

| 宿主机 | 容器 | 用途 |
|---|---|---|
| `/data/dockerData/superset/data/superset_home` | `/app/superset_home` | Superset 上传及运行文件 |
| `/data/dockerData/superset/data/postgres` | `/var/lib/postgresql/data` | Superset 元数据库 |
| `/data/dockerData/superset/data/redis` | `/data` | Redis AOF 数据 |

不再挂载：
- `./docker:/app/docker`：官方 6.1.0 镜像已包含 `docker-bootstrap.sh` 和 `docker-init.sh`；
- `./config:/app/pythonpath`：基础配置和自定义配置已经复制进镜像；
- `requirements-local.txt`：Dockerfile 已复制到 `/app/docker/requirements-local.txt`。

`logs/` 和 `backup/` 是宿主机管理目录，不是当前 Compose Volume。容器日志由 Docker `json-file` logging driver 管理，可通过 `docker compose logs` 查看。

## 4. 配置文件职责

### 4.1 Dockerfile.superset

负责：
- 安装 `pkg-config`、`default-libmysqlclient-dev`、`gcc`、`libssl-dev`；
- 验证基础镜像包含官方启动脚本；
- 将 `requirements-local.txt` 复制到 `/app/docker/requirements-local.txt`；
- 将官方基础配置和自定义覆盖配置复制到 `/app/pythonpath`。

### 4.2 requirements-local.txt

保留现有 Python 驱动：

```text
PyMySQL
mysqlclient==2.3.2
psycopg2-binary
```

- PolarDB-X URI 使用 `mysql+pymysql://`，需要 PyMySQL；
- `mysqlclient` 保留为 MySQL DB-API 驱动；
- PostgreSQL 元数据库需要 psycopg2 驱动。

官方 Superset 6.1.0 `docker-bootstrap.sh` 会在容器启动时读取 `/app/docker/requirements-local.txt` 并安装依赖。文件已复制进镜像，因此不需要挂载宿主机 requirements 文件。由于官方 bootstrap 在各服务启动时执行安装，首次启动需要容器能够访问 Python 包索引；若希望完全离线/构建时安装，需要另行调整 bootstrap 安装策略。

### 4.3 Python 配置加载

镜像内文件：

```text
/app/pythonpath/
├── superset_config.py
└── superset_config_docker.py
```

`superset_config.py` 是官方 6.1.0 Docker 基础配置。它在最后导入 `superset_config_docker.py`，后者覆盖需要自定义的设置。

因此：
- 不要将 `SUPERSET_CONFIG_PATH` 指向 `superset_config_docker.py`；
- 不要修改官方基础配置来放 PolarDB-X 补丁；
- `PYTHONPATH` 包含 `/app/pythonpath`；
- 自定义配置随镜像版本发布，不通过宿主机 Volume 覆盖。

### 4.4 自定义配置保留内容

- Guest Token HS256、Audience、有效期和 Guest Role；
- `EMBEDDED_SUPERSET=True`；
- PolarDB-X `get_schema_names` 补丁；
- PolarDB-X `_show_create_table` DDL Tab 规范化补丁。

生产环境必须在 `deploy/.env` 设置 `SUPERSET_JWT_SECRET`。该值必须与现有后端 `superset.jwt-secret` 最终生效值完全一致。配置不再包含硬编码 JWT 密钥默认值。

## 5. 初始化环境变量

```bash
cd /data/dockerData/superset
cp deploy/.env.example deploy/.env
```

编辑 `deploy/.env`，至少修改：
- `DATABASE_PASSWORD`
- `REDIS_PASSWORD`
- `SUPERSET_SECRET_KEY`
- `ADMIN_PASSWORD`
- `SUPERSET_JWT_SECRET`

`SUPERSET_SECRET_KEY` 与 `SUPERSET_JWT_SECRET` 用途不同，应分别生成。对于已有 Superset 实例，不要随意更换现有 `SUPERSET_SECRET_KEY`，否则可能影响加密保存的数据库连接密码等内容。

`SUPERSET_JWT_SECRET` 必须与后端现有 Guest Token 签名密钥完全一致。若更换，应协调更新后端环境变量/Nacos。

建议生成随机值：

```bash
openssl rand -hex 32
```

PostgreSQL 密码建议使用 URL 安全的字母数字字符，避免基础配置直接拼接 SQLAlchemy URI 时出现特殊字符解析问题。真实 `.env` 不要提交 Git，并限制权限：

```bash
chmod 600 deploy/.env
```

### 5.1 Redis 独立容器、端口与密码

Superset 使用独立的 `superset_redis` 容器，宿主机端口映射为 `16379:6379`。它可以与 Spring Boot 使用的宿主机 Redis 6379 共存。

- 宿主机或外部客户端连接：`宿主机IP:16379`。
- Superset 容器内连接：`redis:6379`，因此 `.env` 的 `REDIS_PORT` 保持 `6379`。
- 在 `.env` 设置 `REDIS_PASSWORD`。Compose 使用此值启用 Redis 认证，并将其传给 Superset；自定义 Python 配置将密码用于缓存和 Celery。
- Redis 健康检查通过 `REDISCLI_AUTH` 认证，并要求返回 `PONG`。

修改 `config/superset_config_docker.py` 后需要重新构建镜像；仅重启容器不会更新镜像里的配置。修改环境变量或 Compose 后，需要重建相关容器：

```bash
cd /data/dockerData/superset/deploy
docker compose --env-file .env -f docker-compose.yml config --quiet
docker compose --env-file .env -f docker-compose.yml build superset
docker compose --env-file .env -f docker-compose.yml up -d --no-deps redis superset superset-worker superset-worker-beat
```

验证认证访问和端口映射：

```bash
docker exec superset_redis redis-cli ping
docker port superset_redis 6379
```

预期分别为 `PONG` 和宿主机 `16379` 映射。第一条命令自动使用容器中的 `REDISCLI_AUTH`；未携带密码的客户端请求应被拒绝。

## 6. 创建数据目录与权限

```bash
mkdir -p /data/dockerData/superset/data/{superset_home,postgres,redis}
mkdir -p /data/dockerData/superset/{logs,backup/database,backup/config}
```

检查 PostgreSQL、Redis 镜像内运行用户 UID，并按实际 UID 设置宿主机目录权限，不要盲目假定 UID：

```bash
docker run --rm --entrypoint sh postgres:17 -c 'id postgres'
docker run --rm --entrypoint sh redis:7 -c 'id redis'
```

Superset 服务按当前 Compose 的官方 bootstrap 兼容方式以 root 启动，以便官方脚本安装本地 Python requirements。后续若要改为非 root 运行，需要先将依赖预装进镜像并调整 bootstrap 的运行时安装逻辑。

## 7. 构建镜像

构建上下文是部署包根目录，而不是 `deploy/`：

```bash
cd /data/dockerData/superset/deploy

docker compose --env-file .env -f docker-compose.yml config

docker compose --env-file .env -f docker-compose.yml build --no-cache
```

确认镜像为 `superset-local:6.1.0`，不要使用 `latest`。

## 8. 启动服务

```bash
docker compose --env-file .env -f docker-compose.yml up -d
docker compose --env-file .env -f docker-compose.yml ps
```

查看初始化：

```bash
docker compose --env-file .env -f docker-compose.yml logs -f superset-init
```

查看 Web：

```bash
docker compose --env-file .env -f docker-compose.yml logs -f superset
```

`superset-init` 成功退出后，Web 和 Worker 才会启动。

## 9. 容器内验证

检查启动脚本：

```bash
docker exec superset_app ls -l \
  /app/docker/docker-bootstrap.sh \
  /app/docker/docker-init.sh
```

检查 Python 驱动：

```bash
docker exec superset_app python -c "import pymysql; print('PyMySQL OK')"
docker exec superset_app python -c "import psycopg2; print('psycopg2 OK')"
docker exec superset_app python -c "import MySQLdb; print('mysqlclient OK')"
```

检查配置加载：

```bash
docker exec superset_app python -c "import superset_config_docker; print(superset_config_docker.__file__)"
docker exec superset_app python -c "import superset_config; print(superset_config.FEATURE_FLAGS)"
docker exec superset_app python -c "import sqlalchemy; print('SQLAlchemy', sqlalchemy.__version__)"
```

自定义配置预期路径：

`/app/pythonpath/superset_config_docker.py`

不要手工升级 SQLAlchemy。PolarDB-X 补丁调用 SQLAlchemy MySQL dialect 的内部 `_show_create_table` 方法，与镜像内 SQLAlchemy 版本耦合。

## 10. PolarDB-X 数据源验收

保持现有 URI：

```text
mysql+pymysql://用户名:密码@10.35.18.254:50494/pigment_tianyu?charset=utf8mb4
```

在 Advanced → Other → Engine Parameters 中保留：

```json
{
  "connect_args": {
    "autocommit": true,
    "init_command": "SET SESSION autocommit = 1"
  }
}
```

确认容器网络可访问 PolarDB-X：

```bash
docker exec superset_app python -c "import socket; s=socket.create_connection(('10.35.18.254', 50494), 5); print('PolarDB-X network OK'); s.close()"
```

依次验收：
1. Test Connection；
2. SQL Lab 执行 `SELECT 1;`；
3. Schema 列表；
4. 表列表；
5. 字段反射。

若 Schema 为空，检查 `POLARDBX_HOST` / `POLARDBX_PORT` 是否与连接 URI 一致，以及账号是否有 `SHOW DATABASES` 权限。若字段反射失败，检查 `SHOW CREATE TABLE` DDL 和 `_show_create_table` 补丁。

## 11. Embedded Dashboard 验收

Superset：
1. 打开目标 Dashboard；
2. `...` → Embed dashboard；
3. 记录 Embed UUID；
4. Allowed Domains 配置前端 Origin（协议、域名、端口，不含页面路径）；
5. 确认 `EMBEDDED_SUPERSET=True`；
6. Guest Role `Public` 仅授予必要查看权限。

后端与 Superset 必须一致：

| 项目 | 后端 | Superset |
|---|---|---|
| 算法 | HS256 | `GUEST_TOKEN_JWT_ALGO` |
| 密钥 | `superset.jwt-secret` | `SUPERSET_JWT_SECRET` |
| Audience | `superset.audience` | `SUPERSET_AUDIENCE` |
| 有效期 | `superset.exp-seconds` | `GUEST_TOKEN_JWT_EXP_SECONDS` |
| 资源 ID | Embed UUID | Embed UUID |

不要将 JWT 密钥放入前端。

当前配置保留 `TALISMAN_ENABLED=False` 以兼容现有嵌入行为。这不是长期公网生产的理想安全状态。上线前应配置 CSP `frame-ancestors` 白名单、验证 HTTPS/反向代理后再评估启用 Talisman。
