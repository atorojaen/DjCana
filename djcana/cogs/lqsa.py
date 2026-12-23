"""Frases de La que se avecina."""

import random

from discord import app_commands
from discord.ext import commands

from ..music.clips import ClipStore
from ..music.track import SourceError
from .music import Music

class Lqsa(commands.Cog):
    def __init__(self, music: Music, store: ClipStore) -> None:
        self.music = music
        self.store = store

    async def cog_check(self, ctx: commands.Context) -> bool:
        return await self.music.cog_check(ctx)

    async def cog_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        await self.music.cog_command_error(ctx, error)

    @commands.hybrid_command(help="Suelta una frase de La que se avecina")
    @app_commands.describe(nombre="Qué audio (vacío: uno al azar)")
    async def lqsa(self, ctx: commands.Context, *, nombre: str | None = None) -> None:
        if not await self.music._check_channel(ctx):
            return
        await ctx.defer()
        try:
            if not self.store.clips:
                raise SourceError("No hay audios guardados. Añade uno con `/lqsa_add`.")
            track = self.store.track(nombre or random.choice(self.store.names()))
            player = await self.music.ensure_player(ctx)
            if player is None:
                return
            result = await player.clip(track)
        except SourceError as error:
            await ctx.send(str(error))
            return
        await ctx.send("La música está en pausa: usa `/resume`." if result == "paused" else track.title)

    @commands.hybrid_command(help="Guarda un audio nuevo a partir de un vídeo")
    @app_commands.describe(
        enlace="Vídeo de YouTube o SoundCloud",
        inicio="Segundo en el que empieza",
        duracion="Cuántos segundos dura (máximo 30)",
        nombre="Cómo lo quieres llamar",
    )
    async def lqsa_add(
        self, ctx: commands.Context, enlace: str, inicio: float, duracion: float, *, nombre: str
    ) -> None:
        try:
            name = self.store.add(nombre, enlace, inicio, duracion)
        except SourceError as error:
            await ctx.send(str(error))
            return
        await ctx.send(f"Guardado: {name}")

    @commands.hybrid_command(help="Borra un audio guardado")
    async def lqsa_borrar(self, ctx: commands.Context, *, nombre: str) -> None:
        await ctx.send("Borrado." if self.store.remove(nombre) else "No tengo ningún audio con ese nombre.")

    @commands.hybrid_command(help="Lista los audios guardados")
    async def lqsa_lista(self, ctx: commands.Context) -> None:
        names = "\n".join(f"• {name}" for name in self.store.names())
        await ctx.send(names[:1900] or "No hay audios guardados.")

    @lqsa.autocomplete("nombre")
    @lqsa_borrar.autocomplete("nombre")
    async def _names(self, interaction, current: str) -> list[app_commands.Choice[str]]:
        return [app_commands.Choice(name=n, value=n) for n in self.store.names(current)[:25]]
