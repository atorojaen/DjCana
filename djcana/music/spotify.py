"""Traduce enlaces de Spotify a búsquedas (Spotify no permite reproducir su audio)."""

import logging
import re

import spotipy
from spotipy.cache_handler import MemoryCacheHandler
from spotipy.oauth2 import SpotifyClientCredentials, SpotifyOauthError

from .track import SEARCH_PREFIX, SourceError, Track

log = logging.getLogger(__name__)

_NO_PLAYLIST = (
    "Spotify no me deja leer esa playlist (pasa con las suyas, como los Top 50, y con las de otras personas). "
    "Prueba con una canción, un álbum o una playlist de SoundCloud."
)

_LINK = re.compile(r"(?:open\.spotify\.com/(?:intl-[\w-]+/)?|^spotify:)(track|album|playlist)[/:]([A-Za-z0-9]+)")


def parse_spotify_link(link: str) -> tuple[str, str]:
    match = _LINK.search(link)
    if not match:
        raise SourceError("Solo entiendo enlaces de canciones, álbumes o playlists de Spotify.")
    return match.group(1), match.group(2)


def _to_track(item: dict) -> Track:
    name = item["name"]
    artists = ", ".join(artist["name"] for artist in item.get("artists", [])[:2])
    title = f"{name} - {artists}" if artists else name
    return Track(title=title, query=f"{SEARCH_PREFIX}{title}")


class SpotifyClient:
    def __init__(self, client_id: str, client_secret: str, max_tracks: int = 100) -> None:
        auth = SpotifyClientCredentials(
            client_id=client_id, client_secret=client_secret, cache_handler=MemoryCacheHandler()
        )
        self._api = spotipy.Spotify(auth_manager=auth, requests_timeout=10, retries=1)
        self._max_tracks = max_tracks

    def tracks(self, link: str) -> list[Track]:
        """Llamada bloqueante: ejecútala en un hilo."""
        kind, item_id = parse_spotify_link(link)
        try:
            if kind == "track":
                return [_to_track(self._api.track(item_id))]
            if kind == "album":
                items = self._api.album_tracks(item_id, limit=50)["items"]
                return [_to_track(item) for item in items][: self._max_tracks]
            return self._playlist(item_id)
        except (spotipy.SpotifyException, SpotifyOauthError) as error:
            log.warning("Spotify ha rechazado %s: %s", link, error)
            if kind == "playlist" and getattr(error, "http_status", None) in (401, 403, 404):
                raise SourceError(_NO_PLAYLIST) from error
            raise SourceError("Spotify no ha querido darme ese enlace. Prueba a buscar la canción por su nombre.") from error

    def _playlist(self, playlist_id: str) -> list[Track]:
        data = self._api.playlist(playlist_id)
        # Desde 2026 el campo se llama "items"; antes, "tracks".
        page = data.get("items") or data.get("tracks")
        if not page:
            raise SourceError(_NO_PLAYLIST)
        entries = (entry.get("item") or entry.get("track") for entry in page["items"])
        return [_to_track(e) for e in entries if e and e.get("name")][: self._max_tracks]
