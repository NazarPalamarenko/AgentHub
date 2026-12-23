"""Validate generated VM mail settings with the actual backend dependencies."""
import importlib.util
from pathlib import Path
import shutil
import tempfile

from dotenv import dotenv_values
from fastapi_mail import ConnectionConfig
from pydantic import EmailStr, TypeAdapter


def main():
    directory = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location("init_local_env", directory / "init-local-env.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        shutil.copy(directory.parent / ".env.example", root)
        values = dotenv_values(module.create(root))
        config = ConnectionConfig(**{
            key: value for key, value in values.items()
            if key.startswith("MAIL_") or key == "USE_CREDENTIALS"
        })
        TypeAdapter(EmailStr).validate_python(values["DEMO_ADMIN_EMAIL"])
        assert config.MAIL_SERVER == "mailpit"
        assert config.MAIL_PORT == 1025
        assert config.USE_CREDENTIALS is False
        assert config.MAIL_STARTTLS is False
        assert config.MAIL_SSL_TLS is False
    print("Generated local mail configuration: valid")


if __name__ == "__main__":
    main()
