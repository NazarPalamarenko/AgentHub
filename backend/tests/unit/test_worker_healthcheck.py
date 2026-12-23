"""Check the actual ARQ probe in a clean interpreter, without Redis or ML."""
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("has_heartbeat", [True, False])
def test_lightweight_probe_uses_ingestion_heartbeat(has_heartbeat):
    code = '''
import sys
from unittest.mock import AsyncMock, patch
from arq.constants import health_check_key_suffix
from arq.worker import check_health
from src.worker.healthcheck import HealthCheckSettings
from src.worker.queues import INGESTION_QUEUE

assert HealthCheckSettings.redis_settings.host == "probe-redis"
assert HealthCheckSettings.redis_settings.port == 6380
assert HealthCheckSettings.redis_settings.database == 3
client = AsyncMock()
client.get.return_value = b"worker heartbeat" if sys.argv[1] == "True" else None
with patch("arq.worker.create_pool", new=AsyncMock(return_value=client)):
    result = check_health(HealthCheckSettings)
assert result == (0 if sys.argv[1] == "True" else 1)
client.get.assert_awaited_once_with(INGESTION_QUEUE + health_check_key_suffix)
client.close.assert_awaited_once()
for name in ("torch", "FlagEmbedding", "src.config", "src.dependencies", "src.worker.arq_worker"):
    assert name not in sys.modules, name
'''
    env = os.environ.copy()
    env["REDIS_URL"] = "redis://probe-redis:6380/3"
    result = subprocess.run(
        [sys.executable, "-c", code, str(has_heartbeat)],
        cwd=Path(__file__).resolve().parents[2],
        env=env, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr
