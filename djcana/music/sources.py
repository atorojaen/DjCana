"""Convierte lo que escribe el usuario en canciones reproducibles.

Versión SoundCloud: para servidores desde los que YouTube bloquea las descargas.
"""

import asyncio
import re
import time
from urllib.parse import parse_qs, urlparse

import yt_dlp

from .spotify import SpotifyClient
from .track import SEARCH_PREFIX, SourceError, Track

# Lista cerrada: así el bot no se puede usar para pedir direcciones de la red
# interna del servidor donde esté desplegado.
_MEDIA_HOSTS = ("soundcloud.com",)
_YOUTUBE_HOSTS = ("youtube.com", "youtu.be")

_SEARCH_RESULTS = 15
# Muchas subidas tienen DRM y solo se sabe al pedirlas.
_MAX_ATTEMPTS = 8
# Versiones que casi nunca son lo que se busca, salvo que se pidan.
_VARIANTS = (
    "remix", "edit", "slowed", "reverb", "sped", "speed", "nightcore", "cover", "mix", "mashup", "bootleg",
    "live", "directo", "karaoke", "instrumental", "remake", "8d", "rmx", "blend", "x", "vs",
)

_YDL_OPTIONS = {
    "format": "bestaudio[format_id!*=preview]",
    "quiet": True,
    "no_warnings": False,
    "noplaylist": True,
    "socket_timeout": 15,
}


def _host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def is_preview(entry: dict) -> bool:
    """SoundCloud solo deja oír 30 segundos de muchas canciones oficiales."""
    formats = entry.get("formats") or []
    return bool(formats) and all("preview" in str(f.get("format_id", "")) for f in formats)


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def rank(entries: list[dict], query: str) -> list[dict]:
    """Ordena los resultados: completos, sin versiones raras y que se parezcan a lo pedido."""
    wanted = _words(query)

    def score(item: tuple[int, dict]) -> tuple:
        position, entry = item
        title = _words(f"{entry.get('title', '')} {entry.get('uploader', '')}")
        variants = len(title.intersection(_VARIANTS) - wanted)
        missing = len(wanted - title) / max(1, len(wanted))
        duration = entry.get("duration") or 0
        odd_length = not 90 <= duration <= 420
        return (odd_length, missing > 0.5, variants, round(missing, 1), position)

    usable = [e for e in entries if e and not is_preview(e) and (e.get("duration") or 0) > 35]
    return [entry for _, entry in sorted(enumerate(usable), key=score)]


def classify(query: str) -> str:
    """Devuelve "spotify", "playlist", "url" o "search"."""
    if query.startswith("spotify:"):
        return "spotify"
    if not query.lower().startswith(("http://", "https://")):
        return "search"

    url = urlparse(query)
    host = (url.hostname or "").lower()
    if _host_matches(host, "open.spotify.com"):
        return "spotify"
    if any(_host_matches(host, domain) for domain in _YOUTUBE_HOSTS):
        raise SourceError("Esta versión no puede usar YouTube. Escribe el nombre de la canción o pega un enlace de SoundCloud.")
    if not any(_host_matches(host, domain) for domain in _MEDIA_HOSTS):
        raise SourceError("Solo acepto enlaces de SoundCloud o Spotify.")
    if url.path == "/playlist" and "list" in parse_qs(url.query):
        return "playlist"
    return "url"


class Resolver:
    def __init__(self, spotify: SpotifyClient | None = None, max_tracks: int = 100) -> None:
        self._spotify = spotify
        self._max_tracks = max_tracks

    async def find(self, query: str) -> list[Track]:
        query = query.strip().strip("<>")
        kind = classify(query)

        if kind == "spotify":
            if self._spotify is None:
                raise SourceError("Spotify no está configurado en este bot.")
            return await asyncio.to_thread(self._spotify.tracks, query)

        if kind == "search":
            info = await self._first_playable(query)
            return [Track(title=info.get("title") or query, query=info.get("webpage_url") or info["url"])]

        if kind == "playlist" or "/sets/" in query:
            info = await self._extract(query, noplaylist=False, extract_flat=True, playlistend=self._max_tracks)
            return [Track(title=e.get("title") or e["url"], query=e["url"]) for e in info.get("entries", []) if e]

        info = await self._extract(query)
        url = info.get("webpage_url") or query
        return [Track(title=info.get("title") or url, query=url)]

    async def stream_url(self, track: Track) -> str:
        if track.local:
            return track.query
        if not track.query.startswith(SEARCH_PREFIX):
            return (await self._extract(track.query))["url"]
        # Canciones de Spotify: se buscan cuando les toca sonar.
        return (await self._first_playable(track.query.removeprefix(SEARCH_PREFIX)))["url"]

    async def _first_playable(self, text: str) -> dict:
        found = await self._extract(f"scsearch{_SEARCH_RESULTS}:{text}", extract_flat=True, noplaylist=False)
        for entry in rank(list(found.get("entries") or []), text)[:_MAX_ATTEMPTS]:
            try:
                return await self._extract(entry.get("webpage_url") or entry["url"])
            except SourceError:
                continue
        raise SourceError(f"En SoundCloud no hay ninguna versión que pueda poner de: {text}")

    async def _extract(self, query: str, **options) -> dict:
        def run() -> dict:
            with yt_dlp.YoutubeDL(_YDL_OPTIONS | options) as ydl:
                return ydl.extract_info(query, download=False)

        try:
            return await asyncio.to_thread(run)
        except yt_dlp.utils.DownloadError as error:
            raise SourceError("No he podido obtener el audio (privado, protegido o no disponible).") from error
