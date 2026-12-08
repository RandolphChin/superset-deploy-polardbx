Superset 6.1.0 + PolarDB-X deployment bundle

Directory layout:
- deploy/docker-compose.yml
- deploy/Dockerfile.superset
- deploy/requirements-local.txt
- deploy/.env.example
- config/superset_config.py (official 6.1.0 Docker base config)
- config/superset_config_docker.py (custom PolarDB-X / Guest Token override)
- data/{superset_home,postgres,redis}/ (host persistence directories)

The official Apache Superset 6.1.0 image already contains
/app/docker/docker-bootstrap.sh and /app/docker/docker-init.sh.
The Dockerfile verifies those scripts and copies the requirements file into
/app/docker/requirements-local.txt. Both Python config files are copied into
/app/pythonpath. The Compose file does NOT bind-mount ./docker or ./config.
Only data directories are bind-mounted.

Prepare:
  cd /data/dockerData/superset
  cp deploy/.env.example deploy/.env
  # Edit deploy/.env and replace all secret placeholders.
  mkdir -p data/superset_home data/postgres data/redis

Build and start:
  cd /data/dockerData/superset/deploy
  docker compose --env-file .env -f docker-compose.yml config
  docker compose --env-file .env -f docker-compose.yml build --no-cache
  docker compose --env-file .env -f docker-compose.yml up -d
  docker compose --env-file .env -f docker-compose.yml ps

Important:
- Keep SUPERSET_SECRET_KEY stable for an existing installation.
- SUPERSET_JWT_SECRET must exactly match the backend Guest Token signing secret.
- PostgreSQL remains internal to Docker. Superset's independent Redis container
  publishes host port 16379 to container port 6379 and requires REDIS_PASSWORD
  from deploy/.env. Superset still uses REDIS_HOST=redis and REDIS_PORT=6379.
  Its caches and Celery connections use the same password. Restrict host port
  16379 to trusted clients.
- Port 8088 remains published to preserve the existing frontend URL.
  Restrict it with firewall rules and preferably put HTTPS reverse proxy in front.
- The official 6.1.0 docker-bootstrap.sh installs the requirements file at
  container startup. The file is inside the image, not a host bind mount.
- PostgreSQL 17 data must not be reused directly with another PostgreSQL major.
- Back up PostgreSQL metadata, superset_home, deploy/.env, and config.
