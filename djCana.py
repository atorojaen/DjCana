import discord
from discord.ext import commands
import yt_dlp
import spotipy
from spotipy.oauth2 import SpotifyClientCredentials, SpotifyOauthError
import asyncio

import os
from dotenv import load_dotenv
import subprocess

# Cargar las variables desde .env
#load_dotenv()

# Leer los valores desde las variables de entorno
SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID")
SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET")
auth_manager = SpotifyClientCredentials(client_id=SPOTIFY_CLIENT_ID, client_secret=SPOTIFY_CLIENT_SECRET)

intents = discord.Intents.default()
intents.messages = True
intents.message_content = True
try:
    spotify = spotipy.Spotify(client_credentials_manager=auth_manager)
    # Prueba una solicitud para verificar si la autenticación funciona
    print("Autenticación exitosa. Verificando acceso...")
    result = spotify.search(q="Imagine Dragons", type="track", limit=1)
    print("¡Acceso concedido! Prueba de búsqueda exitosa.")
except SpotifyOauthError as e:
    print(f"Error de autenticación: {e}")
    
bot = commands.Bot(command_prefix="!", intents=intents)

@bot.event
async def on_ready():
    print(f"Bot conectado como {bot.user}")
    
async def check_empty_channel(voice_client):
    await asyncio.sleep(300)  # Espera 5 minutos
    if voice_client.is_connected():
        channel = voice_client.channel
        if len(channel.members) == 1:  # Solo el bot está en el canal
            await voice_client.disconnect()
            print(f"Desconectado del canal {channel} por inactividad")

async def check_music_inactivity(ctx):
    await asyncio.sleep(300)  # Espera 5 minutos
    if ctx.voice_client and not ctx.voice_client.is_playing():
        await ctx.voice_client.disconnect()
        print(f"Desconectado del canal {ctx.voice_client.channel} por inactividad de música.")
        await ctx.send("Me desconecté del canal por inactividad.")

@bot.command(name="join")
async def join(ctx):
    if ctx.author.voice:
        channel = ctx.author.voice.channel
        await channel.connect()
    else:
        await ctx.send("¡Debes estar en un canal de voz para usar este comando!")

@bot.command(name="leave")
async def leave(ctx):
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
    else:
        await ctx.send("¡No estoy en un canal de voz!")

@bot.command(name="play")
async def play(ctx, url):
    # Verificar si el autor está en un canal de voz
    if not ctx.author.voice:
        await ctx.send("¡Debes estar en un canal de voz para usar este comando!")
        return

    # Conectar al canal de voz solo si el bot no está conectado
    if ctx.voice_client is None:
        channel = ctx.author.voice.channel
        await channel.connect()
    elif ctx.voice_client.channel != ctx.author.voice.channel:
        await ctx.send("¡Ya estoy en un canal de voz! Usa el comando `!leave` para desconectarme primero.")
        return

    if "spotify.com" in url:
        # Procesar enlace de Spotify
        if "track" in url:
            print("URL de canción de Spotify detectada")
            track_info = spotify.track(url)
            track_name = track_info["name"]
            artist_name = track_info["artists"][0]["name"]
            search_query = f"{track_name} {artist_name}"
            await ctx.send(f"Buscando en YouTube: {search_query}")

            # Buscar en YouTube y reproducir
            ydl_opts = {'format': 'bestaudio'}
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(f"ytsearch:{search_query}", download=False)['entries'][0]
                video_url = info['url']
                source = await discord.FFmpegOpusAudio.from_probe(video_url)
                ctx.voice_client.play(source, after=lambda e: print("Terminado:", e))
                await ctx.send(f"Reproduciendo: {track_name} de {artist_name}")
        elif "playlist" in url:
            playlist_info = spotify.playlist(url)
            tracks = playlist_info["tracks"]["items"]
            await ctx.send(f"Reproduciendo {len(tracks)} canciones de la playlist...")

            for item in tracks:
                track = item["track"]
                track_name = track["name"]
                artist_name = track["artists"][0]["name"]
                search_query = f"{track_name} {artist_name}"
                await ctx.send(f"Buscando en YouTube: {search_query}")

                # Buscar en YouTube y reproducir
                ydl_opts = {'format': 'bestaudio'}
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(f"ytsearch:{search_query}", download=False)['entries'][0]
                    video_url = info['url']
                    source = await discord.FFmpegOpusAudio.from_probe(video_url)
                    ctx.voice_client.play(source, after=lambda e: print("Terminado:", e))
                    await ctx.send(f"Reproduciendo: {track_name} de {artist_name}")

    else:
        # Si no es Spotify, trata la URL como un enlace normal
        ydl_opts = {'format': 'bestaudio'}
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            url2 = info['url']
            source = await discord.FFmpegOpusAudio.from_probe(url2)
            ctx.voice_client.play(source)

@bot.command(name="stop")
async def stop(ctx):
    if ctx.voice_client and ctx.voice_client.is_playing():
        ctx.voice_client.stop()
    else:
        await ctx.send("¡No hay música reproduciéndose!")

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
bot.run(DISCORD_TOKEN)
