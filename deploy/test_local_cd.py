"""Run with python -m unittest discover -s deploy -p 'test_*.py' -v.

Exercises release failure ordering with fake Docker, plus real Compose rendering.
No daemon, provider credentials or existing environment files are used.
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASH = os.environ.get("TEST_BASH") or shutil.which("bash")
DIGEST = "ghcr.io/example/agenthub-backend@sha256:" + "a" * 64


class LocalCDTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "deploy").mkdir()
        shutil.copy(ROOT / ".env.example", self.root)
        shutil.copy(ROOT / "deploy/local-release.sh", self.root / "deploy")
        spec = importlib.util.spec_from_file_location("init_env", ROOT / "deploy/init-local-env.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.create = module.create
        self.config = self.create(self.root)

    def test_initializer_preserves_existing_secrets(self):
        before = self.config.read_bytes()
        with self.assertRaises(FileExistsError):
            self.create(self.root)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertIn(b"MAIL_SERVER=mailpit", before)
        self.assertNotIn(b"JWT_SECRET_KEY=CHANGE_ME", before)

    def render(self, override):
        if not shutil.which("docker"):
            self.skipTest("Docker Compose CLI is required")
        env = os.environ.copy()
        env.update(RELEASE_TAG="test-sha", STAGING_ENV_FILE=str(self.config),
                   PUBLIC_HOST="test.example.invalid", COMPOSE_PROFILES="")
        args = ["docker", "compose", "--env-file", str(self.config),
                "-f", str(ROOT / "docker-compose.yml"), "-f", str(ROOT / override),
                "config", "--format", "json", "--no-env-resolution"]
        result = subprocess.run(args, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_local_compose_isolated_and_no_source_mounts(self):
        config = self.render("compose.local-cd.yml")
        self.assertEqual(config["name"], "agenthub-local")
        services = config["services"]
        for name in ("app", "worker"):
            self.assertFalse(services[name].get("ports"))
            self.assertEqual(services[name]["environment"]["PHOENIX_COLLECTOR_ENDPOINT"], "")
            self.assertEqual(services[name]["environment"]["FRONTEND_URL"], "http://localhost:18080")
            self.assertTrue(all(v["type"] == "volume" for v in services[name]["volumes"]))
        for name in ("postgres", "qdrant", "searxng"):
            self.assertFalse(services[name].get("ports"))
        self.assertEqual(services["frontend"]["ports"][0]["host_ip"], "127.0.0.1")
        for name in ("prometheus", "phoenix", "grafana", "loki", "alloy", "llama-judge"):
            self.assertNotIn(name, services)
        self.assertTrue(all(v["name"].startswith("agenthub-local_") for v in config["volumes"].values()))

    def release(self, fail="", configured=True, digest=DIGEST):
        if not BASH:
            self.skipTest("Bash required")
        (self.root / ".env.staging").write_text("MODEL_API_KEY=" + ("test-only" if configured else "CHANGE_ME") + "\n")
        binary = self.root / "bin"
        binary.mkdir()
        scripts = {
            "git": "echo test-sha\n",
            "curl": 'echo "curl $*" >> "$CALL_LOG"\n',
            "docker": 'echo "docker $*" >> "$CALL_LOG"\ncase "$*" in *"$FAIL_AT"*) if [ -n "$FAIL_AT" ]; then exit 1; fi;; esac\n',
        }
        for name, body in scripts.items():
            path = binary / name
            path.write_text("#!/bin/sh\n" + body, newline="\n")
            path.chmod(0o755)
        log = self.root / "calls"
        env = os.environ.copy()
        for key in ("STAGING_ENV_FILE", "BASH_ENV"):
            env.pop(key, None)
        env.update(FAIL_AT=fail, CALL_LOG=log.as_posix(), MOCK_BIN=binary.as_posix())
        result = subprocess.run([BASH, "-c", 'if command -v cygpath >/dev/null; then MOCK_BIN=$(cygpath -u "$MOCK_BIN"); fi; export PATH="$MOCK_BIN:$PATH"; sh deploy/local-release.sh "$1" "$2"',
                                 "test", digest, DIGEST.replace("backend", "frontend")],
                                cwd=self.root, env=env, capture_output=True, text=True)
        return result, log.read_text() if log.exists() else ""

    def test_release_success_and_order(self):
        result, log = self.release()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(log.index("production_preflight"), log.index("stop frontend"))
        self.assertLess(log.index("stop frontend"), log.index("alembic upgrade head"))
        self.assertLess(log.index("alembic upgrade head"), log.index("--wait-timeout 900"))
        self.assertIn("/api/ready", log)
        self.assertTrue((self.root / ".local-deployed-sha").exists())

    def test_failed_pull_keeps_running_app(self):
        result, log = self.release(fail="pull")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("docker pull", log)
        self.assertNotIn("stop frontend", log)

    def test_failed_migration_does_not_start_app(self):
        result, log = self.release(fail="alembic upgrade head")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("alembic upgrade head", log)
        self.assertNotIn("--wait-timeout 900", log)
        self.assertFalse((self.root / ".local-deployed-sha").exists())

    def test_failed_health_does_not_mark_success(self):
        result, log = self.release(fail="--wait-timeout 900")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("--wait-timeout 900", log)
        self.assertNotIn("curl", log)
        self.assertFalse((self.root / ".local-deployed-sha").exists())

    def test_unconfigured_env_stops_before_docker(self):
        result, log = self.release(configured=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(log, "")

    def test_mutable_tag_is_rejected(self):
        result, log = self.release(digest="ghcr.io/example/backend:latest")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(log, "")


if __name__ == "__main__":
    unittest.main()
