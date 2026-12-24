from dataclasses import dataclass


class SourceError(Exception):
    """Error con un mensaje que se puede enseñar al usuario."""


# Marca una canción que todavía hay que buscar.
SEARCH_PREFIX = "search:"


@dataclass(frozen=True)
class Track:
    title: str
    # URL, o SEARCH_PREFIX y el texto a buscar. El enlace de audio
    # se pide justo antes de reproducir porque caduca.
    query: str
    # Solo para recortes: segundo en el que empieza y cuánto dura.
    start: float = 0
    duration: float | None = None
    # True si query es un fichero del disco.
    local: bool = False
