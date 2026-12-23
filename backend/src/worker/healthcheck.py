"""ARQ health-check settings without importing the worker's ML dependency graph.

Use with: arq --check src.worker.healthcheck.HealthCheckSettings
ARQ reads the same queue heartbeat as the real worker; it does not run tasks.
"""
import os

from arq.connections import RedisSettings

from src.worker.queues import INGESTION_QUEUE


class HealthCheckSettings:
    queue_name = INGESTION_QUEUE
    redis_settings = RedisSettings.from_dsn(os.environ["REDIS_URL"])
