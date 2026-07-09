"""BigQuery access layer with a small in-process TTL cache.

Every endpoint hits mart/staging tables (tiny — KBs), but caching keeps
repeated dashboard loads from burning free-tier query bytes and keeps
the UI snappy. TTL 120s is fine for demo data that changes rarely.
"""

import os
from pathlib import Path
from typing import Any

from cachetools import TTLCache, cached
from google.cloud import bigquery


def _load_local_env() -> None:
    """Load simple KEY=VALUE pairs from local .env files for dev runs."""
    backend_dir = Path(__file__).resolve().parents[1]
    project_root = Path(__file__).resolve().parents[3]
    for env_path in (project_root / ".env", backend_dir / ".env"):
        if not env_path.exists():
            continue
        for raw_line in env_path.read_text().splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line.removeprefix("export ").strip()
            key, value = line.split("=", 1)
            value = os.path.expanduser(value.strip().strip("'\""))
            os.environ.setdefault(key.strip(), value)


def _required_env(name: str) -> str:
    _load_local_env()
    value = os.environ.get(name)
    if value:
        return value
    raise RuntimeError(
        f"Missing required environment variable {name}. "
        "Set it before starting the backend, for example: "
        "export PROJECT_ID=healthcare-501215, or create webapp/backend/.env "
        "from webapp/backend/.env.example."
    )


PROJECT_ID = _required_env("PROJECT_ID")

_client: bigquery.Client | None = None
_cache: TTLCache = TTLCache(maxsize=64, ttl=120)


def client() -> bigquery.Client:
    global _client
    if _client is None:
        _client = bigquery.Client(project=PROJECT_ID)
    return _client


@cached(_cache, key=lambda sql, params=None: (sql, tuple(sorted((params or {}).items()))))
def query(sql: str, params: dict[str, Any] | None = None) -> list[dict]:
    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter(k, "STRING", v)
            for k, v in (params or {}).items()
        ]
    )
    rows = client().query(sql, job_config=job_config).result()
    return [dict(r) for r in rows]
