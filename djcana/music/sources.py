"""Convierte lo que escribe el usuario en canciones reproducibles."""

import asyncio
import time
from urllib.parse import parse_qs, urlparse

import yt_dlp

from .spotify import SpotifyClient
from .track import SourceError, Track

# Lista cerrada: así el bot no se puede usar para pedir direcciones de la red
# interna del servidor donde esté desplegado.
_MEDIA_HOSTS = ("youtube.com", "youtu.be", "soundcloud.com")

_YDL_OPTIONS = {
    # YouTube responde 403 a FFmpeg en los enlaces directos; los HLS sí funcionan.
    "format": "bestaudio[protocol^=m3u8]/best[protocol^=m3u8][height<=480]/bestaudio/best",
    "extractor_args": {"youtube": {"player_client": ["web_safari", "web_embedded"]}},
    "quiet": True,
    "no_warnings": False,
    "noplaylist": True,
    "socket_timeout": 15,
}


def _host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def seconds_until_available(info: dict, limit: float = 30) -> float:
    """YouTube entrega el enlace antes de servir el audio (responde 403 hasta entonces).

    Si FFmpeg empieza antes, se salta los primeros trozos y la canción suena a medias.
    """
    available_at = info.get("available_at")
    if not available_at:
        return 0
    return max(0, min(limit, available_at + 0.5 - time.time()))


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
    if not any(_host_matches(host, domain) for domain in _MEDIA_HOSTS):
        raise SourceError("Solo acepto enlaces de YouTube, SoundCloud o Spotify.")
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

        if kind == "playlist":
            info = await self._extract(query, noplaylist=False, extract_flat=True, playlistend=self._max_tracks)
            return [Track(title=e.get("title") or e["url"], query=e["url"]) for e in info.get("entries", []) if e]

        if kind == "search":
            query = f"ytsearch1:{query}"
        info = await self._extract(query, extract_flat=True)
        if "entries" in info:
            entries = list(info["entries"])
            if not entries:
                return []
            info = entries[0]
        url = info.get("webpage_url") or info.get("url") or query
        return [Track(title=info.get("title") or url, query=url)]

    async def stream_url(self, track: Track) -> str:
        info = await self._extract(track.query)
        if "entries" in info:
            entries = list(info["entries"])
            if not entries:
                raise SourceError(f"No he encontrado nada para: {track.title}")
            info = entries[0]
        await asyncio.sleep(seconds_until_available(info))
        return info["url"]

    async def _extract(self, query: str, **options) -> dict:
        def run() -> dict:
            with yt_dlp.YoutubeDL(_YDL_OPTIONS | options) as ydl:
                return ydl.extract_info(query, download=False)

        try:
            return await asyncio.to_thread(run)
        except yt_dlp.utils.DownloadError as error:
            raise SourceError("No he podido obtener el audio (vídeo privado, bloqueado o no disponible).") from error
