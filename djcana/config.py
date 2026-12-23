"""Configuración leída de variables de entorno."""

import os
from collections.abc import Mapping
from dataclasses import dataclass


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    discord_token: str
    spotify_client_id: str | None = None
    spotify_client_secret: str | None = None
    command_prefix: str = "!"
    idle_timeout: int = 300
    data_dir: str = "data"

    @property
    def spotify_enabled(self) -> bool:
        return bool(self.spotify_client_id and self.spotify_client_secret)


def load_config(env: Mapping[str, str] = os.environ) -> Config:
    token = env.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise ConfigError("falta DISCORD_TOKEN (copia .env.example a .env y rellénalo)")

    raw_timeout = env.get("IDLE_TIMEOUT", "").strip() or "300"
    if not raw_timeout.isdigit() or int(raw_timeout) == 0:
        raise ConfigError("IDLE_TIMEOUT debe ser un número de segundos mayor que 0")

    return Config(
        discord_token=token,
        spotify_client_id=env.get("SPOTIFY_CLIENT_ID", "").strip() or None,
        spotify_client_secret=env.get("SPOTIFY_CLIENT_SECRET", "").strip() or None,
        command_prefix=env.get("COMMAND_PREFIX", "").strip() or "!",
        idle_timeout=int(raw_timeout),
        data_dir=env.get("DATA_DIR", "").strip() or "data",
    )
