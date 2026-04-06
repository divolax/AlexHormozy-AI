import os
from dotenv import load_dotenv

load_dotenv()


def get_required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Environment variable '{name}' is required.")
    return value


def get_optional_env(name: str, default: str) -> str:
    value = os.getenv(name, "").strip()
    return value if value else default
