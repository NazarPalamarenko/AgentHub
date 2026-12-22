"""Fail a production release before migrations when required credentials are missing."""
import os
from urllib.parse import urlsplit


def main():
    for name in (
        "JWT_SECRET_KEY", "POSTGRES_PASSWORD", "MODEL_API_KEY", "MAIL_SERVER",
        "MAIL_FROM", "GRAFANA_ADMIN_PASSWORD", "SEARXNG_SECRET",
    ):
        value = os.environ.get(name, "").strip()
        if not value or "change_me" in value.lower() or value.endswith(".local"):
            raise SystemExit(f"Configure {name} for production")
    if len(os.environ["JWT_SECRET_KEY"]) < 32:
        raise SystemExit("JWT_SECRET_KEY must contain at least 32 characters")
    if len(os.environ["GRAFANA_ADMIN_PASSWORD"]) < 12:
        raise SystemExit("Set a strong GRAFANA_ADMIN_PASSWORD")
    if os.environ.get("USE_CREDENTIALS", "true").lower() == "true":
        for name in ("MAIL_USERNAME", "MAIL_PASSWORD"):
            value = os.environ.get(name, "").strip()
            if not value or "change_me" in value.lower():
                raise SystemExit(f"Configure {name} for SMTP authentication")
    judge_host = urlsplit(os.environ.get("JUDGE_BASE_URL", "")).hostname
    if not judge_host or judge_host in {"localhost", "127.0.0.1"}:
        raise SystemExit("Configure a JUDGE_BASE_URL reachable from the containers")


if __name__ == "__main__":
    main()
