"""
Entry point for the UPI ID Extractor Bot.

Run with:  python main.py
"""

from __future__ import annotations

import logging

from telegram.ext import Application, CommandHandler, MessageHandler, filters

from bot.config import BOT_TOKEN, LOG_LEVEL
from bot.logging_config import setup_logging
from bot.handlers import (
    start_command,
    help_command,
    handle_message,
    error_handler,
)

setup_logging(LOG_LEVEL)
logger = logging.getLogger(__name__)


def main() -> None:
    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", start_command))
    application.add_handler(CommandHandler("help", help_command))

    # React to plain text messages and to photo/document/video captions,
    # but never to commands (those are handled above).
    application.add_handler(
        MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, handle_message)
    )

    application.add_error_handler(error_handler)

    logger.info("UPI ID Extractor Bot starting (long polling)...")
    application.run_polling(
        allowed_updates=["message"],  # bot never needs edited_message, channel_post, etc.
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
