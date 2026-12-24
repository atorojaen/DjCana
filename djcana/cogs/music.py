"""Comandos de música."""

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from ..music.player import GuildPlayer
from ..music.sources import Resolver
from ..music.track import SourceError
from .queue_view import QueueView

log = logging.getLogger(__name__)


class Music(commands.Cog):
    def __init__(self, bot: commands.Bot, resolver: Resolver, idle_timeout: int) -> None:
        self.bot = bot
        self.resolver = resolver
        self.idle_timeout = idle_timeout
        self.players: dict[int, GuildPlayer] = {}
        self._locks: dict[int, asyncio.Lock] = {}
        self.panels: dict[int, QueueView] = {}
        self._panel_locks: dict[int, asyncio.Lock] = {}
        self._empty_timers: dict[int, asyncio.Task] = {}

    async def cog_check(self, ctx: commands.Context) -> bool:
        if ctx.guild is None:
            raise commands.NoPrivateMessage()
        return True

    # --- Comandos -----------------------------------------------------------

    @commands.hybrid_command(help="Me conecto a tu canal de voz")
    async def join(self, ctx: commands.Context) -> None:
        await ctx.defer()
        if await self.ensure_player(ctx):
            await ctx.send("¡Conectado!")

    @commands.hybrid_command(aliases=["p"], help="Reproduce un enlace o busca en SoundCloud")
    @app_commands.rename(query="cancion")
    @app_commands.describe(query="Nombre de la canción o enlace")
    async def play(self, ctx: commands.Context, *, query: str) -> None:
        if not await self._check_channel(ctx):
            return
        async with ctx.typing():
            try:
                tracks = await self.resolver.find(query)
            except SourceError as error:
                await ctx.send(str(error))
                return
        if not tracks:
            await ctx.send("No he encontrado nada.")
            return

        player = await self.ensure_player(ctx)
        if player is None:
            return
        busy = player.current is not None or bool(player.queue)
        player.add(tracks)
        await self.refresh_panel(ctx.guild.id)
        if len(tracks) > 1:
            await ctx.send(f"Añadidas {len(tracks)} canciones a la cola.")
        elif busy:
            await ctx.send(f"En cola: {tracks[0].title}")
        elif ctx.interaction:  # Un comando / siempre necesita respuesta.
            await ctx.send(f"Añadida: {tracks[0].title}")

    @commands.hybrid_command(help="Salta la canción actual")
    async def skip(self, ctx: commands.Context) -> None:
        player = await self._active_player(ctx)
        if player:
            await ctx.send("Canción saltada." if player.skip() else "¡No hay música reproduciéndose!")

    @commands.hybrid_command(help="Para la música y vacía la cola")
    async def stop(self, ctx: commands.Context) -> None:
        player = await self._active_player(ctx)
        if player:
            await ctx.send("Música parada." if player.stop() else "¡No hay música reproduciéndose!")

    @commands.hybrid_command(help="Pausa la música")
    async def pause(self, ctx: commands.Context) -> None:
        player = await self._active_player(ctx)
        if player:
            player.voice.pause()
            await ctx.send("Pausado.")

    @commands.hybrid_command(help="Reanuda la música")
    async def resume(self, ctx: commands.Context) -> None:
        player = await self._active_player(ctx)
        if player:
            player.voice.resume()
            await ctx.send("Seguimos.")

    @commands.hybrid_command(name="queue", aliases=["q"], help="Controles y orden de la cola")
    async def show_queue(self, ctx: commands.Context) -> None:
        await self.show_panel(ctx.guild.id, ctx.send)

    # --- Panel --------------------------------------------------------------

    async def show_panel(self, guild_id: int, send) -> None:
        """Publica el panel al final del chat y retira el anterior."""
        async with self._panel_locks.setdefault(guild_id, asyncio.Lock()):
            await self._remove_panel(guild_id)
            view = QueueView(lambda: self.players.get(guild_id))
            try:
                view.message = await send(view.render(), view=view)
            except discord.HTTPException:
                log.warning("No he podido publicar el panel", exc_info=True)
                return
            self.panels[guild_id] = view

    async def refresh_panel(self, guild_id: int) -> None:
        view = self.panels.get(guild_id)
        if view:
            try:
                await view.message.edit(content=view.render(), view=view)
            except discord.HTTPException:
                log.warning("No he podido actualizar el panel", exc_info=True)

    async def _remove_panel(self, guild_id: int) -> None:
        view = self.panels.pop(guild_id, None)
        if view:
            view.stop()
            try:
                await view.message.delete()
            except discord.HTTPException:
                pass  # Ya lo habían borrado.

    @commands.hybrid_command(help="Salgo del canal de voz")
    async def leave(self, ctx: commands.Context) -> None:
        if ctx.voice_client is None:
            await ctx.send("¡No estoy en un canal de voz!")
        elif await self._check_channel(ctx):
            await ctx.defer()
            await self._disconnect(ctx.guild)
            await ctx.send("¡Hasta luego!")

    # --- Errores ------------------------------------------------------------

    async def cog_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if isinstance(error, commands.MissingRequiredArgument):
            await ctx.send(f"Uso: `{ctx.prefix}{ctx.command} {ctx.command.signature}`")
        elif isinstance(error, commands.NoPrivateMessage):
            await ctx.send("Los comandos solo funcionan en un servidor.")
        elif isinstance(error, commands.BadArgument):
            await ctx.send("Algún dato no es válido.")
        else:
            log.error("Error en el comando %s", ctx.command, exc_info=error)
            await ctx.send("Algo ha fallado. Revisa los logs del bot.")

    # --- Conexión -----------------------------------------------------------

    async def _check_channel(self, ctx: commands.Context) -> bool:
        """El usuario está en voz y, si el bot también, en el mismo canal."""
        if not ctx.author.voice:
            await ctx.send("¡Debes estar en un canal de voz para usar este comando!")
            return False
        if ctx.voice_client and ctx.voice_client.channel != ctx.author.voice.channel:
            await ctx.send("¡Ya estoy en otro canal de voz!")
            return False
        return True

    async def _active_player(self, ctx: commands.Context) -> GuildPlayer | None:
        if not await self._check_channel(ctx):
            return None
        player = self.players.get(ctx.guild.id)
        if player is None:
            await ctx.send("¡No estoy en un canal de voz!")
        return player

    async def ensure_player(self, ctx: commands.Context) -> GuildPlayer | None:
        if not await self._check_channel(ctx):
            return None
        try:
            return await self.connect(ctx.author.voice.channel, ctx.channel)
        except SourceError as error:
            await ctx.send(str(error))
            return None

    async def connect(self, target: discord.VoiceChannel, text: discord.abc.Messageable) -> GuildPlayer:
        """Devuelve el reproductor del canal, entrando en él si hace falta."""
        guild = target.guild
        async with self._locks.setdefault(guild.id, asyncio.Lock()):
            if guild.voice_client and guild.voice_client.channel != target:
                raise SourceError("¡Ya estoy en otro canal de voz!")
            player = self.players.get(guild.id)
            if player and player.voice.is_connected():
                player.channel = text
                return player
            if player:
                player.close()
                del self.players[guild.id]

            try:
                if guild.voice_client:
                    await guild.voice_client.disconnect(force=True)
                voice = await target.connect(self_deaf=True)
            except (discord.DiscordException, TimeoutError) as error:
                log.exception("No he podido conectar al canal de voz")
                raise SourceError(
                    "No he podido conectarme. ¿Tengo permisos para entrar y hablar en ese canal?"
                ) from error

            player = GuildPlayer(
                voice,
                text,
                self.resolver,
                self.idle_timeout,
                on_idle=lambda: self._on_idle(guild),
                on_start=lambda: self.show_panel(guild.id, self.players[guild.id].channel.send),
                on_finished=lambda: self.refresh_panel(guild.id),
            )
            self.players[guild.id] = player
            return player

    async def _disconnect(self, guild: discord.Guild) -> None:
        self._cancel_empty_timer(guild.id)
        player = self.players.pop(guild.id, None)
        if player:
            player.close()
        await self._remove_panel(guild.id)
        if guild.voice_client:
            await guild.voice_client.disconnect(force=False)

    async def _on_idle(self, guild: discord.Guild) -> None:
        player = self.players.get(guild.id)
        channel = player.channel if player else None
        await self._disconnect(guild)
        if channel:
            try:
                await channel.send("Me desconecté del canal por inactividad.")
            except discord.HTTPException:
                log.warning("No he podido avisar de la desconexión", exc_info=True)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ) -> None:
        guild = member.guild
        if member.id == self.bot.user.id and after.channel is None:
            # Nos han echado o hemos salido: limpiar.
            self._cancel_empty_timer(guild.id)
            player = self.players.pop(guild.id, None)
            if player:
                player.close()
            await self._remove_panel(guild.id)
            return

        voice = guild.voice_client
        if voice is None:
            return
        if any(not m.bot for m in voice.channel.members):
            self._cancel_empty_timer(guild.id)
        elif guild.id not in self._empty_timers:
            self._empty_timers[guild.id] = asyncio.create_task(self._leave_when_empty(guild))

    async def _leave_when_empty(self, guild: discord.Guild) -> None:
        await asyncio.sleep(self.idle_timeout)
        self._empty_timers.pop(guild.id, None)
        await self._on_idle(guild)

    def _cancel_empty_timer(self, guild_id: int) -> None:
        timer = self._empty_timers.pop(guild_id, None)
        if timer:
            timer.cancel()
