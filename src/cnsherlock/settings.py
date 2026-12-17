import os
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    report_dir: Path = Path("reports")
    timeout: float = Field(default=10, gt=0, le=120)
    port: int = Field(default=0, ge=0, le=65535)


def config_path() -> Path:
    return Path(os.environ.get("CNSHERLOCK_CONFIG", "~/.cnsherlock/config.yaml")).expanduser()


def load_settings() -> Settings:
    path = config_path()
    if not path.exists() and "CNSHERLOCK_CONFIG" not in os.environ:
        return Settings()
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    settings = Settings.model_validate({} if data is None else data)
    directory = settings.report_dir.expanduser()
    if "report_dir" in settings.model_fields_set and not directory.is_absolute():
        directory = path.resolve().parent / directory
    settings.report_dir = directory
    return settings
