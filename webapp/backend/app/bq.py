"""BigQuery access layer with a small in-process TTL cache.

Every endpoint hits mart/staging tables (tiny — KBs), but caching keeps
repeated dashboard loads from burning free-tier query bytes and keeps
the UI snappy. TTL 120s is fine for demo data that changes rarely.
"""

import os
from typing import Any

from cachetools import TTLCache, cached
from google.cloud import bigquery

PROJECT_ID = os.environ["PROJECT_ID"]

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
