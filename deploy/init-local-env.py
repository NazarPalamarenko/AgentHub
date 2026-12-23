"""Create private VM configuration once; never copy or print existing secrets."""
import os
from pathlib import Path
import secrets


def create(root: Path) -> Path:
    database_password = secrets.token_hex(24)
    values = {
        "POSTGRES_PASSWORD": database_password,
        "DATABASE_URL": f"postgresql+asyncpg://agenthub:{database_password}@postgres:5432/agenthub",
        "DATABASE_URL_LOCAL": f"postgresql+asyncpg://agenthub:{database_password}@postgres:5432/agenthub",
        "JWT_SECRET_KEY": secrets.token_hex(32),
        "GRAFANA_ADMIN_PASSWORD": secrets.token_hex(24),
        "SEARXNG_SECRET": secrets.token_hex(32),
        "FRONTEND_URL": "http://localhost:18080",
        "MAIL_SERVER": "mailpit",
        "MAIL_PORT": "1025",
        "MAIL_FROM": "demo@agenthub.test",
        "MAIL_USERNAME": "",
        "MAIL_PASSWORD": "",
        "MAIL_STARTTLS": "false",
        "MAIL_SSL_TLS": "false",
        "USE_CREDENTIALS": "false",
        "JUDGE_BASE_URL": "https://CHANGE_ME_judge_endpoint/v1",
        "JUDGE_MODEL": "CHANGE_ME_judge_model",
        "JUDGE_API_KEY": "CHANGE_ME_judge_key",
        "DEMO_ADMIN_EMAIL": "demo-admin@agenthub.test",
        "DEMO_ADMIN_PASSWORD": secrets.token_hex(16),
    }
    lines = []
    for line in (root / ".env.example").read_text(encoding="utf-8").splitlines():
        key = line.partition("=")[0]
        lines.append(f"{key}={values.pop(key)}" if key in values else line)
    lines.extend(f"{key}={value}" for key, value in values.items())
    target = root / ".env.staging"
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as output:
        output.write("\n".join(lines) + "\n")
    return target


if __name__ == "__main__":
    try:
        create(Path(__file__).resolve().parents[1])
    except FileExistsError:
        raise SystemExit(".env.staging already exists; it was not changed.")
    print("Created .env.staging. Configure MODEL_API_KEY and JUDGE_* before deploying.")
