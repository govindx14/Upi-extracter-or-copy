"""
Configuration loader.

Loads settings from environment variables (and a local .env file via
python-dotenv). The bot token is NEVER hard-coded in source — see
.env.example for the template you copy to .env.
"""

from __future__ import annotations

import os
import sys
import logging

from dotenv import load_dotenv

load_dotenv()  # loads variables from a .env file in the working directory, if present

_logger = logging.getLogger(__name__)

BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()

if not BOT_TOKEN:
    # Fail fast and loudly rather than starting a bot that can never connect.
    print(
        "FATAL: BOT_TOKEN is not set.\n"
        "  1. Copy .env.example to .env\n"
        "  2. Paste the token you got from @BotFather into BOT_TOKEN=...\n",
        file=sys.stderr,
    )
    sys.exit(1)

if LOG_LEVEL not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
    LOG_LEVEL = "INFO"
