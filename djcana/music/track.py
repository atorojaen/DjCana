from dataclasses import dataclass


class SourceError(Exception):
    """Error con un mensaje que se puede enseñar al usuario."""


@dataclass(frozen=True)
class Track:
    title: str
    # URL o búsqueda "ytsearch1:..." que yt-dlp entiende. El enlace de audio
    # se pide justo antes de reproducir porque caduca.
    query: str
    # Solo para recortes: segundo en el que empieza y cuánto dura.
    start: float = 0
    duration: float | None = None
