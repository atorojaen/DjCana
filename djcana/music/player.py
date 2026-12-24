"""Cola de reproducción de un servidor."""

import asyncio
import logging
import random
from collections import deque
from collections.abc import Awaitable, Callable

import discord

from .buffer import Buffered
from .sources import Resolver
from .track import SourceError, Track

log = logging.getLogger(__name__)

# FFmpeg reintenta si la conexión con el origen se corta a media canción.
_BEFORE_OPTIONS = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
_BITRATE_KBPS = 128


async def ffmpeg_source(url: str, start: float = 0, duration: float | None = None) -> discord.AudioSource:
    # Sin from_probe: con los HLS de YouTube calcula 512 kbps y el audio se rompe en Discord.
    # Las opciones de reconexión solo existen para direcciones de internet.
    before = _BEFORE_OPTIONS if url.startswith("http") else ""
    if start:
        before = f"{before} -ss {start}"
    options = f"-vn -t {duration}" if duration else "-vn"
    source = Buffered(discord.FFmpegOpusAudio(url, bitrate=_BITRATE_KBPS, before_options=before, options=options))
    await asyncio.to_thread(source.wait_ready)
    return source


class Interruptible(discord.AudioSource):
    """La canción, con la posibilidad de colar un recorte encima: mientras suena, ella espera."""

    def __init__(self, main: discord.AudioSource) -> None:
        self.main = main
        self._clip: tuple[discord.AudioSource, list[bytes]] | None = None

    def interrupt(self, clip: discord.AudioSource, first_frame: bytes) -> None:
        old, self._clip = self._clip, (clip, [first_frame])
        if old:
            old[0].cleanup()

    def is_opus(self) -> bool:
        return True

    def read(self) -> bytes:
        # discord.py llama a esto desde el hilo de audio.
        current = self._clip
        if current:
            clip, pending = current
            data = pending.pop() if pending else clip.read()
            if data:
                return data
            clip.cleanup()
            if self._clip is current:
                self._clip = None
        return self.main.read()

    def cleanup(self) -> None:
        if self._clip:
            self._clip[0].cleanup()
            self._clip = None
        self.main.cleanup()


class GuildPlayer:
    def __init__(
        self,
        voice: discord.VoiceClient,
        channel: discord.abc.Messageable,
        resolver: Resolver,
        idle_timeout: float,
        on_idle: Callable[[], Awaitable[None]],
        make_source: Callable[..., Awaitable[discord.AudioSource]] = ffmpeg_source,
        min_duration: float = 2.0,
        on_start: Callable[[], Awaitable[None]] | None = None,
        on_finished: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.voice = voice
        self.channel = channel
        self.current: Track | None = None
        self.queue: deque[Track] = deque()
        self.history: deque[Track] = deque(maxlen=50)
        self._on_start = on_start
        self._on_finished = on_finished
        self._rewinding = False
        self._resolver = resolver
        self._idle_timeout = idle_timeout
        self._on_idle = on_idle
        self._make_source = make_source
        self._min_duration = min_duration
        self._added = asyncio.Event()
        self._skip = False
        self._source: Interruptible | None = None
        self._prepared: tuple[Track, asyncio.Task[str]] | None = None
        self._task = asyncio.create_task(self._run())

    def add(self, tracks: list[Track]) -> None:
        self.queue.extend(tracks)
        self._added.set()
        self._prepare_next()

    # Las posiciones se buscan por identidad: la cola puede haber cambiado
    # desde que el usuario vio el panel.
    def _index(self, track: Track) -> int | None:
        return next((i for i, t in enumerate(self.queue) if t is track), None)

    def move(self, track: Track, offset: int) -> bool:
        index = self._index(track)
        if index is None:
            return False
        del self.queue[index]
        self.queue.insert(max(0, min(len(self.queue), index + offset)), track)
        self._prepare_next()
        return True

    def remove(self, track: Track) -> bool:
        index = self._index(track)
        if index is None:
            return False
        del self.queue[index]
        self._prepare_next()
        return True

    def shuffle(self) -> None:
        random.shuffle(self.queue)
        self._prepare_next()

    async def clip(self, track: Track) -> str:
        """Suelta un recorte ya: "mixed" (encima de la canción), "queued" o "paused"."""
        if self.voice.is_paused():
            return "paused"
        playing = self._source
        if playing is not None:
            url = await self._resolver.stream_url(track)
            source = await self._make_source(url, track.start, track.duration)
            first = await asyncio.to_thread(source.read)
            if not first:
                source.cleanup()
                raise SourceError(f"No he podido reproducir: {track.title}")
            if self._source is playing:
                playing.interrupt(source, first)
                return "mixed"
            source.cleanup()  # La canción ha terminado mientras tanto.
        self.queue.appendleft(track)
        self._added.set()
        return "queued"

    def skip(self) -> bool:
        if self.current is None:
            return False
        self._skip = True
        self.voice.stop()
        return True

    def previous(self) -> bool:
        if not self.history:
            return False
        track = self.history.pop()
        if self.current is None:
            self.queue.appendleft(track)
            self._added.set()
        else:
            # La actual vuelve a la cola, justo detrás de la anterior.
            self.queue.appendleft(self.current)
            self.queue.appendleft(track)
            self._rewinding = True
            self.skip()
        return True

    def stop(self) -> bool:
        had_something = self.current is not None or bool(self.queue)
        self.queue.clear()
        self.skip()
        return had_something

    def close(self) -> None:
        self.queue.clear()
        self.current = None
        self._discard_prepared()
        if self._task is not asyncio.current_task():
            self._task.cancel()

    # Pedir el audio tarda unos segundos, así que el
    # de la siguiente canción se pide mientras suena la actual.
    def _prepare_next(self) -> None:
        if self._source is None or not self.queue:
            return
        track = self.queue[0]
        if self._prepared and self._prepared[0] is track:
            return
        self._discard_prepared()
        task = asyncio.create_task(self._resolver.stream_url(track))
        # Si falla, se volverá a intentar cuando le toque sonar.
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        self._prepared = (track, task)

    def _discard_prepared(self) -> None:
        if self._prepared:
            self._prepared[1].cancel()
            self._prepared = None

    async def _stream_url(self, track: Track) -> str:
        if self._prepared and self._prepared[0] is track:
            task = self._prepared[1]
            self._prepared = None
            try:
                return await task
            except Exception:
                log.warning("Falló la preparación de %s; reintento", track.title, exc_info=True)
        return await self._resolver.stream_url(track)

    async def _run(self) -> None:
        while True:
            if not self.queue:
                self._added.clear()
                try:
                    await asyncio.wait_for(self._added.wait(), self._idle_timeout)
                except TimeoutError:
                    await self._on_idle()
                    return
                continue

            self.current = self.queue.popleft()
            self._skip = False
            self._rewinding = False
            track = self.current
            try:
                await self._play(track)
                if track.duration is None and not self._rewinding:
                    self.history.append(track)
            except SourceError as error:
                await self._say(str(error))
            except Exception:
                log.exception("Fallo al reproducir %s", self.current.title)
                await self._say(f"No he podido reproducir: {self.current.title}")
            finally:
                self.current = None
            if not self.queue and track.duration is None and self._on_finished:
                await self._on_finished()

    async def _play(self, track: Track) -> None:
        url = await self._stream_url(track)
        source = await self._make_source(url, track.start, track.duration)
        if self._skip:  # Han pedido saltarla mientras se preparaba.
            source.cleanup()
            return

        loop = asyncio.get_running_loop()
        finished = asyncio.Event()

        def after(error: Exception | None) -> None:
            # discord.py llama a esto desde otro hilo.
            if error:
                log.error("Error de audio: %s", error)
            loop.call_soon_threadsafe(finished.set)

        started = loop.time()
        wrapped = Interruptible(source)
        self.voice.play(wrapped, after=after)
        self._source = wrapped
        self._prepare_next()
        try:
            # Los recortes no se anuncian: ya responde el comando.
            if track.duration is None:
                if self._on_start:
                    await self._on_start()
                else:
                    await self._say(f"Reproduciendo: {track.title}")
            await finished.wait()
        finally:
            self._source = None
        # Si FFmpeg no consigue abrir el audio, "termina" al instante y sin error.
        if track.duration is None and not self._skip and loop.time() - started < self._min_duration:
            raise SourceError(f"No he podido reproducir el audio de: {track.title}")

    async def _say(self, message: str) -> None:
        try:
            await self.channel.send(message)
        except discord.HTTPException:
            log.warning("No he podido escribir en el canal", exc_info=True)
