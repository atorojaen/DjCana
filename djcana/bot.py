"""Creación del bot y carga de comandos."""

import logging
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from .cogs.lqsa import Lqsa
from .cogs.music import Music
from .config import Config
from .music.clips import ClipStore
from .music.sources import Resolver
from .music.spotify import SpotifyClient

log = logging.getLogger(__name__)


class DjCana(commands.Bot):
    def __init__(self, config: Config) -> None:
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(
            command_prefix=config.command_prefix,
            intents=intents,
            # Los títulos vienen de fuera: que nunca puedan mencionar a nadie.
            allowed_mentions=discord.AllowedMentions.none(),
            allowed_contexts=app_commands.AppCommandContext(guild=True, dm_channel=False, private_channel=False),
        )
        self.config = config

    async def setup_hook(self) -> None:
        spotify = None
        if self.config.spotify_enabled:
            spotify = SpotifyClient(self.config.spotify_client_id, self.config.spotify_client_secret)
        else:
            log.warning("Sin credenciales de Spotify: los enlaces de Spotify no funcionarán")
        music = Music(self, Resolver(spotify), self.config.idle_timeout)
        await self.add_cog(music)
        await self.add_cog(Lqsa(music, ClipStore(Path(self.config.data_dir) / "lqsa.json")))
        synced = await self.tree.sync()  # Publica los comandos / en Discord.
        log.info("Publicados %d comandos /", len(synced))

    async def on_ready(self) -> None:
        log.info("Bot conectado como %s", self.user)


def create_bot(config: Config) -> DjCana:
    return DjCana(config)
