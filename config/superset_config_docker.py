"""
Custom settings for Superset 6.1.0 + PolarDB-X.

Copied into /app/pythonpath/superset_config_docker.py in the image.
The official /app/pythonpath/superset_config.py imports this module as
the final Docker-specific override. Do not patch the base config.
"""
import logging
import os
import re
from urllib.parse import quote as _quote

from sqlalchemy.dialects.mysql.pymysql import MySQLDialect_pymysql
from sqlalchemy.engine import reflection

logger = logging.getLogger(__name__)

# ----------------------------------------------------------------------
# Embedded dashboard / Guest Token settings
# ----------------------------------------------------------------------
# Must exactly match the existing backend superset.jwt-secret value.
# Fail closed if the production secret is not configured.
GUEST_TOKEN_JWT_SECRET = os.environ["SUPERSET_JWT_SECRET"]
GUEST_TOKEN_JWT_ALGO = "HS256"
GUEST_TOKEN_JWT_EXP_SECONDS = int(
    os.environ.get("GUEST_TOKEN_JWT_EXP_SECONDS", "300")
)
GUEST_TOKEN_JWT_AUDIENCE = os.environ.get("SUPERSET_AUDIENCE", "superset")
GUEST_ROLE_NAME = os.environ.get("GUEST_ROLE_NAME", "Public")

# Retained to match the currently working embed setup.
# Before public production exposure, configure and test CSP/Talisman allowlists.
TALISMAN_ENABLED = False

# Merge with the base config's feature flags rather than discarding defaults.
try:
    from superset_config import FEATURE_FLAGS as _BASE_FEATURE_FLAGS
except Exception:
    _BASE_FEATURE_FLAGS = {}

FEATURE_FLAGS = {
    **_BASE_FEATURE_FLAGS,
    "EMBEDDED_SUPERSET": True,
}

# ----------------------------------------------------------------------
# Redis authentication for caching and Celery
# ----------------------------------------------------------------------
from superset_config import (  # noqa: E402
    CACHE_CONFIG as _BASE_CACHE_CONFIG,
    CeleryConfig as _BaseCeleryConfig,
    REDIS_CELERY_DB,
    REDIS_HOST,
    REDIS_PORT,
    REDIS_RESULTS_DB,
)

REDIS_PASSWORD = os.environ.get("REDIS_PASSWORD", "")
CACHE_CONFIG = {
    **_BASE_CACHE_CONFIG,
    "CACHE_REDIS_PASSWORD": REDIS_PASSWORD or None,
}
DATA_CACHE_CONFIG = CACHE_CONFIG
THUMBNAIL_CACHE_CONFIG = CACHE_CONFIG

_REDIS_AUTH = f":{_quote(REDIS_PASSWORD, safe='')}@" if REDIS_PASSWORD else ""
_REDIS_URL = f"redis://{_REDIS_AUTH}{REDIS_HOST}:{REDIS_PORT}"


class CeleryConfig(_BaseCeleryConfig):
    broker_url = f"{_REDIS_URL}/{REDIS_CELERY_DB}"
    result_backend = f"{_REDIS_URL}/{REDIS_RESULTS_DB}"


CELERY_CONFIG = CeleryConfig

# ----------------------------------------------------------------------
# PolarDB-X compatibility patches
# ----------------------------------------------------------------------
# Defaults preserve the currently documented endpoint; override through env.
POLARDBX_HOST = os.environ.get("POLARDBX_HOST", "10.35.18.43")
POLARDBX_PORT = int(os.environ.get("POLARDBX_PORT", "8527"))


def _is_polardbx_connection(connection):
    try:
        url = connection.engine.url
        return url.host == POLARDBX_HOST and url.port == POLARDBX_PORT
    except Exception:
        return False


# Patch A: PolarDB-X schema enumeration.
_original_mysql_get_schema_names = MySQLDialect_pymysql.get_schema_names


@reflection.cache
def _polardbx_get_schema_names(self, connection, **kwargs):
    if not _is_polardbx_connection(connection):
        return _original_mysql_get_schema_names(self, connection, **kwargs)

    result = connection.exec_driver_sql("SHOW DATABASES")
    return [row[0] for row in result]


MySQLDialect_pymysql.get_schema_names = _polardbx_get_schema_names


# Patch B: normalize leading tabs in PolarDB-X SHOW CREATE TABLE DDL so
# SQLAlchemy's existing MySQL reflection parser can process the definition.
_original_mysql_show_create_table = MySQLDialect_pymysql._show_create_table


def _polardbx_show_create_table(
    self, connection, table, charset=None, full_name=None
):
    ddl = _original_mysql_show_create_table(
        self,
        connection,
        table,
        charset=charset,
        full_name=full_name,
    )

    if (
        _is_polardbx_connection(connection)
        and isinstance(ddl, str)
        and ddl.startswith("CREATE TABLE ")
    ):
        ddl = re.sub(r"(?m)^\t+", "  ", ddl)

    return ddl


MySQLDialect_pymysql._show_create_table = _polardbx_show_create_table

logger.info(
    "Loaded PolarDB-X compatibility patches for %s:%s",
    POLARDBX_HOST,
    POLARDBX_PORT,
)
