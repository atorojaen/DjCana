# DjCana 🎧

Bot de Discord que pone música de SoundCloud en tu canal de voz. También entiende enlaces de Spotify: lee el título y el artista y busca la canción en SoundCloud.

> **Versión SoundCloud** (rama `soundcloud`), para servidores desde los que YouTube bloquea las descargas. Muchas canciones oficiales tienen DRM o solo dejan oír 30 segundos, así que a veces suena una versión subida por otra persona (un directo, un remix…). Los audios de `lqsa` de serie son ficheros que hay que dejar en `data/clips/` (no van en el repositorio).

## Comandos

Escribe `/` en Discord para verlos todos. También funcionan con `!`.

| Comando | Qué hace |
| --- | --- |
| `!play <enlace o texto>` (`!p`) | Reproduce o añade a la cola |
| `!skip` | Salta la canción actual |
| `!pause` / `!resume` | Pausa y reanuda |
| `!queue` (`!q`) | Panel con anterior, pausa y siguiente, y para ordenar la cola. Sale solo con cada canción |
| `!stop` | Para y vacía la cola |
| `!join` / `!leave` | Entra o sale del canal de voz |
| `!help` | Lista de comandos |
| `!lqsa [nombre]` | Frase de La que se avecina, incluso encima de la música |
| `!lqsa_add <enlace> <inicio> <segundos> <nombre>` | Guarda un audio nuevo |
| `!lqsa_borrar <nombre>` / `!lqsa_lista` | Borra o lista los audios |

El bot se desconecta solo si pasa 5 minutos sin música o sin nadie en el canal.

## Configuración

### 1. Crear el bot en Discord

1. En el [portal de desarrolladores](https://discord.com/developers/applications), crea una aplicación y copia el token en la sección **Bot**.
2. En esa misma sección activa **Message Content Intent** (sin esto el bot no lee los comandos).
3. En **OAuth2 → URL Generator** marca el scope `bot` y los permisos *View Channels*, *Send Messages*, *Connect* y *Speak*. Abre la URL generada para invitarlo a tu servidor.

### 2. Spotify (opcional)

Crea una app en el [panel de Spotify](https://developer.spotify.com/dashboard) y copia el Client ID y el Client Secret. Limitaciones actuales de Spotify:

- La cuenta propietaria de la app necesita **Premium**.
- Las canciones y álbumes funcionan; el contenido de **playlists ajenas** ya no se puede leer.

### 3. Variables de entorno

```bash
cp .env.example .env
```

Rellena al menos `DISCORD_TOKEN`. No subas nunca `.env` al repositorio.

## Ejecutar

### Con Docker (recomendado)

```bash
docker compose up -d --build
```

```bash
docker compose logs -f
```

### En local

Necesitas Python 3.11 o superior, [FFmpeg](https://ffmpeg.org/) y [Deno](https://deno.com/) (en macOS: `brew install ffmpeg deno`).

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m djcana
```

## Despliegue

El bot solo necesita conexiones salientes: no hay que abrir puertos ni tener dominio. Vale cualquier máquina que esté siempre encendida y tenga Docker:

```bash
git clone https://github.com/atorojaen/DjCana.git
```

```bash
cd DjCana
```

Crea el `.env` en esa máquina y arranca con `docker compose up -d --build`.

> **Ojo con los servidores en la nube:** YouTube bloquea a menudo las IP de centros de datos ("Sign in to confirm you're not a bot"). Un equipo en casa (mini PC, Raspberry Pi de 64 bits) suele dar menos problemas.

### Automático con GitHub Actions

Cada vez que se sube algo a `main` se pasan las pruebas y, si van bien, se despliega por SSH (`.github/workflows/deploy.yml`).

1. En el servidor: instala Docker y `rsync`, crea la carpeta `djcana` en el usuario de despliegue y pon dentro el `.env`.
2. Crea una clave SSH solo para esto y autoriza la pública en el servidor.
3. En GitHub, **Settings → Secrets and variables → Actions**:

| Tipo | Nombre | Valor |
| --- | --- | --- |
| Secret | `DEPLOY_SSH_KEY` | Clave privada |
| Secret | `DEPLOY_KNOWN_HOSTS` | Salida de `ssh-keyscan -p <puerto> <servidor>` |
| Variable | `DEPLOY_HOST` | IP o dominio del servidor |
| Variable | `DEPLOY_USER` | Usuario SSH |
| Variable | `DEPLOY_PORT` | Opcional, por defecto 22 |
| Variable | `DEPLOY_PATH` | Opcional, por defecto `djcana` |

Mientras no exista `DEPLOY_HOST`, solo se ejecutan las pruebas.

## Mantenimiento

SoundCloud cambia de vez en cuando. Si deja de reproducir, lo primero es actualizar `yt-dlp` reconstruyendo sin caché:

```bash
docker compose build --no-cache
```

```bash
docker compose up -d
```

## Estructura

```
djcana/
├── __main__.py      # Punto de entrada
├── bot.py           # Cliente de Discord
├── config.py        # Variables de entorno
├── cogs/music.py    # Comandos
└── music/
    ├── player.py    # Cola por servidor
    ├── sources.py   # Enlaces y búsquedas (yt-dlp)
    ├── spotify.py   # Enlaces de Spotify
    └── track.py     # Tipos comunes
tests/               # Pruebas (pytest)
```

## Pruebas

```bash
.venv/bin/python -m pytest
```

## Aviso

Reproducir audio de SoundCloud con un bot puede incumplir sus condiciones de servicio. Úsalo en servidores privados y bajo tu responsabilidad.
