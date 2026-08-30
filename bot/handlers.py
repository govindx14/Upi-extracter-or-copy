"""
Telegram update handlers.

Design notes
------------
- We only react to messages that are sent/forwarded directly to the bot in a
  private chat. There is no need for (and this bot does not request) any
  special permission to "read" a user's chats — Telegram bots can only ever
  see messages that are sent to them directly or that are sent in a group
  they're a member of (and even then, only if group privacy mode is off).
  Since this bot is meant to be used by forwarding messages to it in a 1:1
  chat, the default BotFather privacy settings are already correct and no
  extra permissions are needed.

- "One-tap copy" reality check (see README for the full explanation):
  Telegram's Bot API has no way to reach into a phone's OS clipboard by
  itself. There are exactly two bot-side mechanisms that get you a one-tap
  copy experience inside Telegram:
    1. Monospace ("code") formatting - tapping the text copies it. Works on
       every Telegram client version, no special Bot API feature required.
    2. `copy_text` on an InlineKeyboardButton (Bot API 7.10+, Dec 2024) -
       renders a dedicated "Copy" button that copies the given text and
       shows a small "Copied" toast. Requires python-telegram-bot >= 21.9.
  We use BOTH: the UPI ID is always sent in monospace, and a Copy button is
  added on top wherever the installed library version supports it.
"""

from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes
from telegram.helpers import escape_markdown

from .extractor import extract_upi_ids
from .fields import extract_labeled_fields

logger = logging.getLogger(__name__)

try:
    # Available in python-telegram-bot >= 21.9 (Bot API 7.10+)
    from telegram import CopyTextButton

    _COPY_BUTTON_SUPPORTED = True
except ImportError:  # older library version
    _COPY_BUTTON_SUPPORTED = False


START_TEXT = (
    "👋 *UPI ID Extractor Bot*\n\n"
    "Forward or paste any payment message here and I'll pull out the UPI "
    "ID\\(s\\) for you — no more manually selecting and copying text\\.\n\n"
    "Send me a message like:\n"
    "`6205738629\\-2@ybl`\n`600`\n`Name \\- ABC`\n\n"
    "Type /help for details\\."
)

HELP_TEXT = (
    "*How to use*\n"
    "1\\. Forward a payment message to me, or paste it directly\\.\n"
    "2\\. I scan the text \\(and photo captions\\) for payment details\\.\n"
    "3\\. Every value is sent back in monospace \\(tap it to copy\\), plus a "
    "*Copy* button where supported\\.\n\n"
    "*What I can pick out*\n"
    "• UPI ID \\(labeled or bare, e\\.g\\. `9876543210@ybl`\\)\n"
    "• Bank Name\n"
    "• Account Holder Name / Holder Name\n"
    "• IFSC Code\n"
    "• Account Number\n\n"
    "*UPI vs\\. email*\n"
    "I ignore email addresses like `abc@gmail\\.com` — I only treat the part "
    "after `@` as a UPI handle when it does *not* contain a dot, since real "
    "email domains always do \\(`gmail\\.com`, `yahoo\\.co\\.in`, etc\\.\\), "
    "while UPI handles \\(`ybl`, `oksbi`, `paytm`, `icici`\\.\\.\\.\\) never do\\."
)


async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(START_TEXT, parse_mode=ParseMode.MARKDOWN_V2)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(HELP_TEXT, parse_mode=ParseMode.MARKDOWN_V2)


# Telegram inline-button labels have a length ceiling; keep our own short
# so labels like "Account Holder Name" never get rejected.
_MAX_BUTTON_LABEL_LENGTH = 30


def _copy_button(label: str, value: str) -> InlineKeyboardButton | None:
    """Build a single 'Copy <field>' button if the installed PTB version supports it."""
    if not _COPY_BUTTON_SUPPORTED:
        return None
    try:
        btn_label = f"📋 {label}"
        if len(btn_label) > _MAX_BUTTON_LABEL_LENGTH:
            btn_label = "📋 Copy"
        return InlineKeyboardButton(btn_label, copy_text=CopyTextButton(text=value))
    except Exception:
        logger.warning("copy_text button unavailable, falling back to monospace-only reply")
        return None


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if message is None:
        return

    text = message.text or message.caption
    chat_id = message.chat_id

    if not text:
        # e.g. a photo/sticker/document with no caption - nothing to scan.
        return

    try:
        fields = extract_labeled_fields(text)
        bare_upi_ids = extract_upi_ids(text)
    except Exception:
        # Never log the raw text here - just that extraction failed.
        logger.exception("Extraction failed for chat_id=%s", chat_id)
        await message.reply_text(
            "⚠️ Something went wrong while scanning that message. Please try again."
        )
        return

    # A "UPI ID: xxx" labeled line and a bare "xxx" UPI-shaped token in the
    # same message point at the same value — don't show it twice.
    labeled_upi = fields.get("UPI ID", "").lower()
    extra_upi_ids = [u for u in bare_upi_ids if u.lower() != labeled_upi]

    items: list[tuple[str, str]] = list(fields.items())
    items.extend(("UPI ID", u) for u in extra_upi_ids)

    if not items:
        logger.info("chat_id=%s extracted_count=0", chat_id)
        await message.reply_text(
            "❌ No payment details found in that message.\n"
            "I look for a UPI ID (like `9876543210@ybl`) and/or labeled "
            "fields such as Bank Name, Account Holder Name, IFSC Code and "
            "Account Number.",
            parse_mode=ParseMode.MARKDOWN,
        )
        return

    # Privacy: log only counts/metadata, never the message content or the
    # extracted values themselves.
    logger.info("chat_id=%s extracted_count=%d", chat_id, len(items))

    body_lines = ["✅ *Details found:*"]
    keyboard_rows = []
    for label, value in items:
        safe_label = escape_markdown(label, version=2)
        safe_value = escape_markdown(value, version=2, entity_type="code")
        body_lines.append(f"\n*{safe_label}:*\n`{safe_value}`")

        button = _copy_button(label, value)
        if button is not None:
            keyboard_rows.append([button])

    reply_markup = InlineKeyboardMarkup(keyboard_rows) if keyboard_rows else None

    await message.reply_text(
        "\n".join(body_lines),
        parse_mode=ParseMode.MARKDOWN_V2,
        reply_markup=reply_markup,
    )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Unhandled exception while processing an update", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ An unexpected error occurred. Please try again."
            )
        except Exception:
            logger.exception("Failed to notify user about the error")
