import asyncio
from collections import deque
from types import SimpleNamespace

import pytest

from djcana.cogs.queue_view import QueueView
from djcana.config import ConfigError, load_config
from djcana.music.buffer import Buffered
from djcana.music.clips import ClipStore
from djcana.music.player import GuildPlayer, Interruptible
from djcana.music.sources import classify, rank, Resolver
from djcana.music.spotify import parse_spotify_link
from djcana.music.track import SourceError, Track


def test_config_requires_token():
    with pytest.raises(ConfigError):
        load_config({})


def test_config_defaults():
    config = load_config({"DISCORD_TOKEN": "x"})
    assert (config.command_prefix, config.idle_timeout, config.spotify_enabled) == ("!", 300, False)


@pytest.mark.parametrize(
    "query, kind",
    [
        ("imagine dragons believer", "search"),
        ("https://soundcloud.com/artista/cancion", "url"),
        ("https://open.spotify.com/intl-es/track/abc123", "spotify"),
    ],
)
def test_classify(query, kind):
    assert classify(query) == kind


@pytest.mark.parametrize(
    "url", ["http://169.254.169.254/latest", "http://localhost:8000", "https://soundcloud.com.evil.test/x", "https://youtu.be/abc"]
)
def test_classify_rejects_other_hosts(url):
    with pytest.raises(SourceError):
        classify(url)


def test_parse_spotify_link():
    assert parse_spotify_link("https://open.spotify.com/intl-es/album/abc123?si=1") == ("album", "abc123")
    assert parse_spotify_link("spotify:track:abc123") == ("track", "abc123")


class FakeVoice:
    def __init__(self):
        self.played = []
        self._after = None

    def play(self, source, after):
        self.played.append(source)
        self._after = after

    def stop(self):
        after, self._after = self._after, None
        if after:
            after(None)


def _urls(voice):
    return [source.main for source in voice.played]


class FakeChannel:
    async def send(self, message):
        pass


class FakeResolver:
    async def stream_url(self, track):
        if track.query == "broken":
            raise SourceError("roto")
        return track.query


async def _wait_until(condition):
    async with asyncio.timeout(2):
        while not condition():
            await asyncio.sleep(0.01)


def test_player_plays_queue_in_order_and_leaves_when_idle():
    async def scenario():
        voice, idle = FakeVoice(), asyncio.Event()

        async def on_idle():
            idle.set()

        async def make_source(url, *args):
            return url

        player = GuildPlayer(voice, FakeChannel(), FakeResolver(), 0.05, on_idle, make_source)
        player.add([Track("A", "a"), Track("B", "broken"), Track("C", "c")])

        await _wait_until(lambda: _urls(voice) == ["a"])
        assert player.skip()
        await _wait_until(lambda: _urls(voice) == ["a", "c"])
        voice.stop()
        async with asyncio.timeout(2):
            await idle.wait()

    asyncio.run(scenario())


def test_player_reports_audio_that_ends_immediately():
    async def scenario():
        voice, messages = FakeVoice(), []

        class Channel:
            async def send(self, message):
                messages.append(message)

        async def nothing():
            pass

        async def make_source(url, *args):
            return url

        player = GuildPlayer(voice, Channel(), FakeResolver(), 5, nothing, make_source)
        player.add([Track("A", "a")])
        await _wait_until(lambda: _urls(voice) == ["a"])
        voice.stop()
        await _wait_until(lambda: any("No he podido" in m for m in messages))
        player.close()

    asyncio.run(scenario())


class Frames:
    def __init__(self, *frames):
        self.frames = list(frames)

    def is_opus(self):
        return True

    def read(self):
        return self.frames.pop(0) if self.frames else b""

    def cleanup(self):
        pass


def test_clip_interrupts_song_and_song_resumes():
    source = Interruptible(Frames(b"s1", b"s2"))
    assert source.read() == b"s1"
    source.interrupt(Frames(b"c2"), b"c1")
    assert [source.read() for _ in range(4)] == [b"c1", b"c2", b"s2", b""]


def test_queue_can_be_reordered():
    async def scenario():
        async def nothing():
            pass

        player = GuildPlayer(FakeVoice(), FakeChannel(), FakeResolver(), 5, nothing)
        a, b, c = Track("A", "a"), Track("B", "b"), Track("A", "a")
        player.queue.extend([a, b, c])
        assert player.move(c, -1) and player.queue[1] is c
        assert player.move(a, 10) and player.queue[-1] is a
        assert player.remove(c) and list(player.queue) == [b, a]
        assert not player.remove(c)
        player.close()

    asyncio.run(scenario())


def test_clip_store_saves_and_validates(tmp_path):
    store = ClipStore(tmp_path / "lqsa.json")
    store.add("  Mi   Audio ", "https://soundcloud.com/a/b", 3, 5)
    assert ClipStore(tmp_path / "lqsa.json").track("mi audio").start == 3
    with pytest.raises(SourceError):
        store.add("x", "http://localhost/x", 0, 5)
    with pytest.raises(SourceError):
        store.add("x", "https://soundcloud.com/a/b", 0, 500)


def test_player_goes_back_to_previous_song():
    async def scenario():
        voice = FakeVoice()

        async def nothing():
            pass

        async def make_source(url, *args):
            return url

        player = GuildPlayer(voice, FakeChannel(), FakeResolver(), 5, nothing, make_source, min_duration=0)
        assert not player.previous()
        player.add([Track("A", "a"), Track("B", "b")])
        await _wait_until(lambda: _urls(voice) == ["a"])
        voice.stop()
        await _wait_until(lambda: _urls(voice) == ["a", "b"])
        assert player.previous()
        await _wait_until(lambda: _urls(voice) == ["a", "b", "a"])
        assert [t.query for t in player.queue] == ["b"]
        voice.stop()
        await _wait_until(lambda: _urls(voice) == ["a", "b", "a", "b"])
        player.close()

    asyncio.run(scenario())


def test_buffer_preserves_frames_and_end():
    source = Buffered(Frames(b"1", b"2", b"3"), preload_seconds=0.02)
    source.wait_ready()
    assert [source.read() for _ in range(5)] == [b"1", b"2", b"3", b"", b""]


def test_panel_has_playback_controls():
    async def scenario():
        player = SimpleNamespace(
            current=Track("A", "a"), queue=deque(), history=deque(), voice=SimpleNamespace(is_paused=lambda: True)
        )
        view = QueueView(lambda: player)
        assert "Sonando" in view.render()
        assert view.pause.label == "Reanudar" and view.back.disabled and not view.forward.disabled
        view.to_components()

    asyncio.run(scenario())


def test_search_skips_previews_and_prefers_the_original():
    def entry(title, duration, format_id="hls_aac_160k"):
        return {"title": title, "duration": duration, "formats": [{"format_id": format_id}]}

    preview = entry("Gasolina Daddy Yankee", 30, "hls_mp3_preview")
    remix = entry("Daddy Yankee Gasolina (Remix)", 200)
    original = entry("Daddy Yankee - Gasolina", 214)
    other = entry("Otra cosa", 200)
    assert rank([preview, remix, other, original, None], "gasolina daddy yankee") == [original, remix, other]
    assert rank([original, remix], "gasolina daddy yankee remix")[0] == remix


def test_next_song_is_prepared_while_the_current_one_plays():
    async def scenario():
        voice, asked = FakeVoice(), []

        class Resolver:
            async def stream_url(self, track):
                asked.append(track.query)
                return track.query

        async def nothing():
            pass

        async def make_source(url, *args):
            return url

        player = GuildPlayer(voice, FakeChannel(), Resolver(), 5, nothing, make_source, min_duration=0)
        a, b, c = Track("A", "a"), Track("B", "b"), Track("C", "c")
        player.add([a, b, c])
        await _wait_until(lambda: asked == ["a", "b"])
        player.move(c, -1)  # ahora la siguiente es C
        await _wait_until(lambda: asked == ["a", "b", "c"])
        voice.stop()
        await _wait_until(lambda: _urls(voice) == ["a", "c"])
        await _wait_until(lambda: asked == ["a", "b", "c", "b"])
        assert asked.count("c") == 1  # no se ha vuelto a pedir
        player.close()

    asyncio.run(scenario())


def test_clip_from_disk(tmp_path):
    (tmp_path / "lqsa.json").write_text('{"hola": {"file": "hola.opus", "start": 0, "duration": 2}}')
    store = ClipStore(tmp_path / "lqsa.json")
    with pytest.raises(SourceError):
        store.track("hola")
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / "hola.opus").write_bytes(b"x")
    track = store.track("hola")
    assert track.local and asyncio.run(Resolver().stream_url(track)) == track.query
