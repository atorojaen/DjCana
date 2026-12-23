"""Audio cargado por adelantado.

discord.py envía un trozo cada 20 ms y, si uno se retrasa, recupera el tiempo
perdido mandando los siguientes de golpe: se oye acelerado. Con unos segundos
de margen en memoria, los tirones de la red no llegan al canal.
"""

import queue
import threading

import discord

FRAMES_PER_SECOND = 50


class Buffered(discord.AudioSource):
    def __init__(self, source: discord.AudioSource, seconds: int = 5, preload_seconds: float = 1) -> None:
        self._source = source
        self._frames: queue.Queue[bytes] = queue.Queue(maxsize=seconds * FRAMES_PER_SECOND)
        self._preload = int(preload_seconds * FRAMES_PER_SECOND)
        self._ready = threading.Event()
        self._closed = threading.Event()
        self._finished = False
        threading.Thread(target=self._fill, daemon=True).start()

    def wait_ready(self, timeout: float = 15) -> None:
        """Bloquea hasta tener margen suficiente: llámalo desde un hilo."""
        self._ready.wait(timeout)

    def _fill(self) -> None:
        try:
            while not self._closed.is_set():
                frame = self._source.read()
                self._put(frame)
                if not frame:
                    return
                if self._frames.qsize() >= self._preload:
                    self._ready.set()
        except Exception:
            self._put(b"")
            raise
        finally:
            self._ready.set()

    def _put(self, frame: bytes) -> None:
        while not self._closed.is_set():
            try:
                self._frames.put(frame, timeout=0.1)
                return
            except queue.Full:
                pass

    def read(self) -> bytes:
        if self._finished:
            return b""
        while not self._closed.is_set():
            try:
                frame = self._frames.get(timeout=0.1)
            except queue.Empty:
                continue
            self._finished = not frame
            return frame
        return b""

    def is_opus(self) -> bool:
        return self._source.is_opus()

    def cleanup(self) -> None:
        self._closed.set()
        self._source.cleanup()
