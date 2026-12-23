"""Panel de reproducción: controles y cola."""

from collections.abc import Callable

import discord

from ..music.player import GuildPlayer
from ..music.track import Track

PAGE_SIZE = 10


class QueueView(discord.ui.View):
    def __init__(self, get_player: Callable[[], GuildPlayer | None]) -> None:
        super().__init__(timeout=None)  # Lo retira el cog al sustituirlo.
        self.get_player = get_player
        self.message: discord.Message | None = None
        self.page = 0
        self.selected: Track | None = None
        self._shown: list[Track] = []

    def render(self) -> str:
        """Actualiza los controles y devuelve el texto del panel."""
        player = self.get_player()
        queue = list(player.queue) if player else []
        if not any(t is self.selected for t in queue):
            self.selected = None
        pages = max(1, -(-len(queue) // PAGE_SIZE))
        self.page = max(0, min(self.page, pages - 1))
        first = self.page * PAGE_SIZE
        self._shown = queue[first : first + PAGE_SIZE]

        lines = []
        if player and player.current:
            lines.append(f"▶️ **Sonando:** {player.current.title[:90]}")
        for number, track in enumerate(self._shown, start=first + 1):
            marker = "👉 " if track is self.selected else ""
            lines.append(f"{marker}{number}. {track.title[:90]}")
        if queue:
            lines.append(f"-# Página {self.page + 1}/{pages} · {len(queue)} en cola")
        elif not lines:
            lines.append("La cola está vacía.")
        else:
            lines.append("No hay nada más en la cola.")

        self.pick.options = [
            discord.SelectOption(label=f"{first + i + 1}. {t.title}"[:100], value=str(i), default=t is self.selected)
            for i, t in enumerate(self._shown)
        ] or [discord.SelectOption(label="Cola vacía", value="0")]
        self.pick.disabled = not self._shown
        for button in (self.up, self.down, self.top, self.delete):
            button.disabled = self.selected is None
        self.previous.disabled = self.page == 0
        self.following.disabled = self.page >= pages - 1
        self.mix.disabled = len(queue) < 2

        paused = bool(player and player.current and player.voice.is_paused())
        self.pause.label = "Reanudar" if paused else "Pausa"
        self.pause.emoji = "▶️" if paused else "⏸️"
        self.pause.disabled = self.forward.disabled = not (player and player.current)
        self.back.disabled = not (player and player.history)
        return "\n".join(lines)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        voice = interaction.guild.voice_client
        if voice and interaction.user.voice and interaction.user.voice.channel == voice.channel:
            return True
        await interaction.response.send_message("Entra en mi canal de voz para tocar la cola.", ephemeral=True)
        return False

    async def _redraw(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(content=self.render(), view=self)

    def _follow_selected(self) -> None:
        player = self.get_player()
        for index, track in enumerate(player.queue if player else []):
            if track is self.selected:
                self.page = index // PAGE_SIZE

    async def _move(self, interaction: discord.Interaction, offset: int) -> None:
        player = self.get_player()
        if player and self.selected:
            player.move(self.selected, offset)
            self._follow_selected()
        await self._redraw(interaction)

    @discord.ui.button(label="Anterior", emoji="⏮️", style=discord.ButtonStyle.primary, row=0)
    async def back(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.get_player()
        if player:
            player.previous()
        await interaction.response.defer()  # Al empezar la canción llega un panel nuevo.

    @discord.ui.button(label="Pausa", emoji="⏸️", style=discord.ButtonStyle.primary, row=0)
    async def pause(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.get_player()
        if player:
            if player.voice.is_paused():
                player.voice.resume()
            else:
                player.voice.pause()
        await self._redraw(interaction)

    @discord.ui.button(label="Siguiente", emoji="⏭️", style=discord.ButtonStyle.primary, row=0)
    async def forward(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.get_player()
        if player:
            player.skip()
        await interaction.response.defer()

    @discord.ui.select(placeholder="Elige una canción para moverla o quitarla", row=1)
    async def pick(self, interaction: discord.Interaction, select: discord.ui.Select) -> None:
        index = int(select.values[0])
        self.selected = self._shown[index] if index < len(self._shown) else None
        await self._redraw(interaction)

    @discord.ui.button(label="Subir", emoji="⬆️", row=2)
    async def up(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._move(interaction, -1)

    @discord.ui.button(label="Bajar", emoji="⬇️", row=2)
    async def down(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._move(interaction, 1)

    @discord.ui.button(label="La siguiente", emoji="⏫", row=2)
    async def top(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.get_player()
        await self._move(interaction, -len(player.queue) if player else 0)

    @discord.ui.button(label="Quitar", emoji="🗑️", style=discord.ButtonStyle.danger, row=2)
    async def delete(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.get_player()
        if player and self.selected:
            player.remove(self.selected)
        await self._redraw(interaction)

    @discord.ui.button(emoji="◀️", row=3)
    async def previous(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.page -= 1
        await self._redraw(interaction)

    @discord.ui.button(emoji="▶️", row=3)
    async def following(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.page += 1
        await self._redraw(interaction)

    @discord.ui.button(label="Mezclar", emoji="🔀", row=3)
    async def mix(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        player = self.get_player()
        if player:
            player.shuffle()
        await self._redraw(interaction)

    @discord.ui.button(label="Actualizar", emoji="🔄", row=3)
    async def reload(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self._redraw(interaction)
