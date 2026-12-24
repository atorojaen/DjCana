import logging

from dotenv import load_dotenv

from .bot import create_bot
from .config import ConfigError, load_config


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        config = load_config()
    except ConfigError as error:
        raise SystemExit(f"Error de configuración: {error}") from error
    create_bot(config).run(config.discord_token, log_handler=None)


if __name__ == "__main__":
    main()
